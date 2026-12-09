## Summary
- 

## Verification Checklist
- [ ] `uv run ruff check src tests benchmarks scripts UAT` passes
- [ ] `cd frontend && npm test && npm run build` passes (and `src/mixer_studio_server/static_ui/` synced if `frontend/src/` changed)
- [ ] `uv run pytest tests/ -q` passes (with regression tests added for bug fixes / security boundaries)
- [ ] Zero personal filesystem paths, private hostnames, or non-permissive core dependencies introduced
