# Store operator traces separately

The trace service writes append-only events and indexes by run ID. Agents send timing, cost, version and status fields. The dashboard reads aggregate metrics and the trace endpoint provides bounded pages in insertion order. Production access requires internal routing and authentication at the gateway. The initial service uses one SQLite writer deployment with a persistent volume.
