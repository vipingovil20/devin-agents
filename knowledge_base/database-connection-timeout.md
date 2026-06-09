# Database Connection Pool Exhaustion

## Symptoms
- Service returns HTTP 503 Service Unavailable
- Logs show: `Connection timeout after Xs`, `Pool exhausted`
- DB connection pool utilization at 100%
- Large queue of waiting requests

## Root Cause Patterns
1. **Slow queries** — long-running DB transactions holding connections
2. **Connection leaks** — connections not properly closed/returned to pool
3. **Traffic spike** — sudden load exceeding pool capacity
4. **Misconfigured pool** — pool size too small for workload

## Immediate Resolution Steps
1. Check DB connection count: `SHOW STATUS LIKE 'Threads_connected';`
2. Identify long-running queries: `SHOW PROCESSLIST;` or `pg_stat_activity`
3. Kill blocking queries:
   - MySQL: `KILL QUERY <process_id>;`
   - Postgres: `SELECT pg_cancel_backend(<pid>);`
4. Temporarily increase max pool size in config: `DB_MAX_CONNECTIONS=100`
5. Restart the affected service pod to release leaked connections

## Long-term Fix
- Add connection pool monitoring/alerting (alert at 80% utilization)
- Implement query timeouts: `statement_timeout = 5000ms`
- Use PgBouncer or ProxySQL as connection pooler
- Audit code for missing `connection.close()` or missing `with` blocks
- Add read replicas for read-heavy workloads

## Previous Occurrences
- 2024-08-10: payment-service — resolved by increasing pool size + killing 47 stale queries
- 2024-11-22: order-service — resolved by adding PgBouncer

## Owner
Platform / Database Team

## Related Runbooks
- runbooks/database/connection-pool.md
- runbooks/database/slow-query-analysis.md
