# Integration candidate - not a production release

The source trees of GB-QAI V4 and the market data/PostgreSQL branch have been
combined. The checked-in generated builder is still the previous main version.
Rebuild with python builder/make.py, run the complete test suite, and commit
the rebuilt builder before promoting to main.

Legacy global user and LLM state remains. PostgreSQL-backed authenticated AI
memory, user isolation and live order execution are not certified by this merge.
Do not expose the legacy application to multiple traders or production traffic.
