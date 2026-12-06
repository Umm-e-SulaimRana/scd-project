# Route scouts through the fetch service (approach B, builds on A) conflict-b
# Route scouts through the fetch service (approach B: per-scout allow-list)

# Route scouts through the fetch service (approach A: single gateway)
 main

Scouts use one internal HTTP API to retrieve public data. The tool service owns host validation, robots policy, throttling, caching and sanitization. Kubernetes permits external HTTPS for the tool service and limits the remaining pods to namespace services and DNS. Connector credentials, if later required, belong in that service. The policy needs a live verification on a cluster that enforces NetworkPolicy.
