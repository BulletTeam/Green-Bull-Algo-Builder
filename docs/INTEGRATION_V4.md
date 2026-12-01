# Integration release gate

The GB-QAI V4 and market data/PostgreSQL source trees are combined. The generated
builder must be rebuilt from the merged sources and match the committed file.

The integration-only CI job records a rebuilt builder on the integration branch
only after both Python test matrices pass and the artifacts match byte-for-byte.
No workflow here publishes to main; promotion requires reviewing the exact
tested commit. Other branches require the checked-in builder to be current.

Legacy global user and LLM state remains. PostgreSQL-backed authenticated AI
memory, full user isolation and live order execution are not certified by this
merge. Do not expose the legacy application to multiple traders or production
traffic. Offline smoke fixtures do not represent live financial data.
