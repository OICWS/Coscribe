# Remove unused merge-train helpers (shipped)

Why: Two offline helpers had no workflow or application caller. Their isolated tests did not verify the actual merge path.

## Shipped
- Removed both helpers and only their own tests. The candidate workflow, prefix verifier, main-push CI and merge checks are unchanged.
