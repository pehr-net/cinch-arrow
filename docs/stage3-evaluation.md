# Performance on Stage 3, the self-hosted compiler

Cinch's install gives the Stage 3 compiler: `compiler/`, written in Cinch, built by the
four-stage ladder (the Rust seed builds Stage 1, Stage 1 builds Stage 2, Stage 2 builds
Stage 3, and Stages 2 and 3 must agree byte for byte). Everything measured before this
page used the seed. This page starts over on Stage 3: build it on the VM, time each stage,
run the Arrow gold tests and the FlatBuffers suite with it, then the benches.

## Building it

`python3 infra/stage3.py fetch`, then `python3 infra/stage3.py build`: upstream's ladder,
`tooling/bootstrap.sh build --stage N` for N = 0 to 3 in turn, with `CINCH_HEAP_LIMIT=2G`
and `-j 3`, in the build sandbox (no network) on the VM (4 cores, 7.9 GB). Main `d7a1b47e4`,
2026-12-20; the stage-0 seed is upstream's pin `00f57ec7`, built from source.

| Stage | What builds it | Wall | Peak memory |
| --- | --- | --- | --- |
| 0 | cargo, the Rust seed | 945 s | 6.9 GB |
| 1 | the seed, compiling `compiler/` | 659 s | 3.2 GB |
| 2 | Stage 1 | 351 s | 2.0 GB |
| 3 | Stage 2 | 186 s | 1.9 GB |

36 minutes from a cold cache; the Stage 3 binary is 28.6 MB. The peak is the Rust build of
the seed, within 1 GB of the VM's memory; the self-hosted stages stay under 2 GB each. Not
yet run: `bootstrap.sh check`, which also requires Stages 2 and 3 to agree byte for byte.
