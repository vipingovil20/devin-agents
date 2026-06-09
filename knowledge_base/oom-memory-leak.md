# Out-of-Memory (OOM) / Memory Leak

## Symptoms
- Pod restarted with reason: OOMKilled
- Memory usage steadily growing (no plateau)
- Heap dumps show large object retention
- GC pause times increasing

## Root Cause Patterns
1. **Unbounded caches** — LRU cache without max size
2. **Event listener leaks** — listeners added but never removed
3. **Large batch processing** — loading entire dataset into memory
4. **Circular references** — preventing garbage collection

## Immediate Resolution Steps
1. Increase pod memory limit temporarily: `memory: "2Gi"`
2. Restart the affected pod to release memory
3. Enable heap profiling:
   - Python: `py-spy dump --pid <pid>` or `memray`
   - Node.js: `node --expose-gc --heap-prof`
   - Java: `jmap -dump:format=b,file=heap.hprof <pid>`
4. Check for runaway processes: `top -p <pid>` or `kubectl top pod`

## Long-term Fix
- Add memory limit and request in Kubernetes manifests
- Set cache max size: `maxsize=10000, ttl=3600`
- Use weak references for large object graphs
- Add memory alerting: alert at 80% of limit
- Review recent PRs touching caching or data loading code

## Owner
Application / SRE Team

## Related Runbooks
- runbooks/kubernetes/oom-kill.md
- runbooks/performance/heap-profiling.md
