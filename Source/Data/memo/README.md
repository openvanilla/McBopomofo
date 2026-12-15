Historical curation notes for McBopomofo lexicon data (not read by the build or
runtime; see ../exclusion.txt for active exclusions and
../scripts/find_covered_phrases.py to check for covered phrases).

blacklist.txt:
    Unwanted phrase+Bopomofo pairs (e.g., cross-word collocations) kept out of
    phrase suggestions.

covered_by_others.txt:
    Phrases already covered by combining existing shorter phrases/unigrams in
    the current data (either skipped during import or pruned).

covered_by_singles.txt:
    Two-character phrases pruned because single-character (unigram)
    frequencies already cover them.

falsecount.txt:
    Phrases removed due to inflated false-positive corpus counts, pending
    cleanup of the original textpool files.
