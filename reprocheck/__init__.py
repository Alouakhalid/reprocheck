"""ReproCheck - evidence-grounded reproducibility audits for research papers.

Every verdict the engine reports is tied to a quote that was verified to
exist in the paper itself. If the model cannot point at the text, the check
is reported as unverified instead of guessed.
"""

__version__ = "1.0.0"
__all__ = ["__version__"]
