import sqlite3
import unittest

from src.bellek import coping, load_dataset, open_store, recall, related


EARLY = "2026-11-20"
LATE = "2026-11-24"


def statement(key, episode, quote, cue=None, *, date=EARLY, speaker="user"):
    return dict(id=key, episode_id=episode, quote=quote, source=f"Defter / {key}",
                speaker=speaker, said_on=date,
                ring="Duygulanım" if cue == "gerilim" else "Düşünme", cue=cue)


def placement(key, episode, pole, source):
    return dict(id=key, construct_id="sira", episode_id=episode, pole=pole,
                source_statement=source)


def appraisal(key, episode, dimension, value, source):
    return dict(id=key, episode_id=episode, dimension=dimension, value=value,
                source_statement=source)


def dataset(**tables):
    data = {table: [] for table in ("episodes", "statements", "constructs", "placements", "appraisals")}
    data.update(tables)
    return data


def fixture():
    return dataset(
        episodes=[
            dict(id="a", title="İlk prova", topic="müzik"),
            dict(id="b", title="Söz devri", topic="toplantı"),
            dict(id="c", title="İkinci prova", topic="müzik"),
        ],
        statements=[
            statement("a1", "a", "Gerildim.", "gerilim"),
            statement("a2", "a", "İşaret belirsizdi.", "zaman"),
            statement("a3", "a", "Birlikte başlamak istedim.", "zaman"),
            statement("b1", "b", "Gerildim.", "gerilim"),
            statement("b2", "b", "Sözün bana geçtiğini çıkarmalıydım.", "sorumluluk"),
            statement("b3", "b", "Bekleyebildim.", date=LATE),
            statement("bm", "b", "Herhalde müdahale edemedi.", "zaman", speaker="model"),
            statement("c1", "c", "İşareti açık gördüm.", "isaret"),
        ],
        constructs=[dict(id="sira", left_label="Çıkarmalıydım", right_label="İşaret açıktı",
                         source_statement="a2")],
        placements=[placement("pa", "a", "left", "a2"), placement("pb", "b", "left", "b2"),
                    placement("pc", "c", "right", "c1")],
        appraisals=[appraisal("hedef", "a", "goal", "Birlikte başlamak", "a3"),
                    appraisal("kullanici", "b", "coping", "available", "b3"),
                    appraisal("model", "b", "coping", "unavailable", "bm")],
    )


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.db = open_store()
        self.addCleanup(self.db.close)
        load_dataset(self.db, fixture())

    def test_personal_construct_changes_topic_neighbour_and_retains_source(self):
        self.assertEqual([r["episode_id"] for r in related(self.db, "a")], ["c"])
        result = related(self.db, "a", "sira", EARLY)
        self.assertEqual([r["episode_id"] for r in result], ["b"])
        self.assertEqual(result[0]["source_statement"], "b2")
        self.assertEqual(result[0]["source"], "Defter / b2")

    def test_revised_or_model_placement_does_not_rewrite_the_historical_view(self):
        load_dataset(self.db, dataset(
            statements=[statement("b4", "b", "Bu ayrım burada uymuyor.", date=LATE)],
            placements=[placement("revizyon", "b", "neither", "b4"),
                        placement("oneri", "b", "right", "bm")]))
        self.assertEqual([r["episode_id"] for r in related(self.db, "a", "sira", EARLY)], ["b"])
        self.assertEqual(list(related(self.db, "a", "sira", LATE)), [])

    def test_coping_needs_the_users_own_same_episode_answer_at_the_time(self):
        early = {r["episode_id"]: r for r in coping(self.db, EARLY)}
        late = {r["episode_id"]: r for r in coping(self.db, LATE)}
        self.assertEqual(set(early), {"a", "b"})
        self.assertEqual(early["a"]["goal"], "Birlikte başlamak")
        self.assertEqual(early["b"]["state"], "unknown")
        self.assertEqual(late["b"]["state"], "available")
        self.assertEqual(late["b"]["evidence"], "Bekleyebildim.")
        self.assertEqual(late["b"]["source"], "Defter / b3")
        self.assertEqual(late["a"]["state"], "unknown")

    def test_recall_is_cue_sensitive_distinct_and_read_only(self):
        changes = self.db.total_changes
        baseline = list(recall(self.db, [], EARLY))
        timing = list(recall(self.db, ["zaman", "zaman"], EARLY))
        social = list(recall(self.db, ["sorumluluk"], EARLY))
        self.assertEqual((timing[0]["episode_id"], timing[0]["hits"]), ("a", 1))
        self.assertEqual(next(r for r in timing if r["episode_id"] == "b")["hits"], 0)
        self.assertEqual((social[0]["episode_id"], social[0]["source"]), ("b", "Defter / b2"))
        self.assertEqual(list(recall(self.db, [], EARLY)), baseline)
        self.assertEqual(self.db.total_changes, changes)

    def test_each_matching_cue_points_to_one_user_statement(self):
        load_dataset(self.db, dataset(statements=[
            statement("a-extra", "a", "El işaretini gördüm.", "isaret"),
            statement("a-tekrar", "a", "Aynı işareti tekrar gördüm.", "isaret"),
        ]))
        row = recall(self.db, ["zaman", "isaret"], EARLY)[0]
        self.assertEqual(row["hits"], 2)
        self.assertEqual({m["cue"] for m in row["matches"]}, {"zaman", "isaret"})
        self.assertEqual(len(row["matches"]), row["hits"])
        self.assertTrue(all(m["source"] and m["quote"] for m in row["matches"]))

    def test_later_sources_change_rank_only_after_their_date(self):
        load_dataset(self.db, dataset(statements=[
            statement("c2", "c", "Söz alma sırası bana geçti.", "sorumluluk", date=LATE)]))
        before = {r["episode_id"]: r["hits"] for r in recall(self.db, ["sorumluluk"], EARLY)}
        after = {r["episode_id"]: r["hits"] for r in recall(self.db, ["sorumluluk"], LATE)}
        self.assertEqual((before["c"], after["c"]), (0, 1))

    def test_a_new_coping_answer_preserves_the_previous_one(self):
        load_dataset(self.db, dataset(
            statements=[statement("b5", "b", "Bugün anlatırken seçeneğim yoktu diyorum.",
                                  date="2026-11-25")],
            appraisals=[appraisal("daha-sonra", "b", "coping", "unavailable", "b5")]))
        old = next(r for r in coping(self.db, LATE) if r["episode_id"] == "b")
        new = next(r for r in coping(self.db, "2026-11-25") if r["episode_id"] == "b")
        self.assertEqual((old["state"], old["source"]), ("available", "Defter / b3"))
        self.assertEqual((new["state"], new["source"]), ("unavailable", "Defter / b5"))

    def test_reimport_is_idempotent_and_conflict_rolls_back_entire_batch(self):
        before = list(recall(self.db, [], LATE))
        load_dataset(self.db, fixture())
        self.assertEqual(list(recall(self.db, [], LATE)), before)
        with self.assertRaises((ValueError, sqlite3.IntegrityError)):
            load_dataset(self.db, dataset(statements=[
                statement("yeni", "a", "Geçici işaret.", "gecici"),
                statement("a2", "a", "Eski ifadeyi değiştirme girişimi.")]))
        self.assertTrue(all(r["hits"] == 0 for r in recall(self.db, ["gecici"], LATE)))

    def test_sources_from_another_episode_cannot_support_a_placement_or_appraisal(self):
        for bad in [dataset(placements=[placement("hatali", "b", "left", "a1")]),
                    dataset(appraisals=[appraisal("hatali", "b", "coping", "available", "a2")])]:
            with self.subTest(bad=bad), self.assertRaises((ValueError, sqlite3.IntegrityError)):
                load_dataset(self.db, bad)


if __name__ == "__main__":
    unittest.main()
