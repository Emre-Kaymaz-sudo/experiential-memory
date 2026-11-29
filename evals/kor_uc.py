"""Compatibility entry point for trials started with python -m evals.kor_uc."""

from .blind import *  # Re-export the original module's public functions.


if __name__ == "__main__":
    main()
