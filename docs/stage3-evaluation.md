# Performance on Stage 3, the self-hosted compiler

Cinch's install gives the Stage 3 compiler: `compiler/`, written in Cinch, built by the
four-stage ladder (the Rust seed builds Stage 1, Stage 1 builds Stage 2, Stage 2 builds
Stage 3, and Stages 2 and 3 must agree byte for byte). Everything measured before this
page used the seed. This page starts over on Stage 3: build it on the VM, time each stage,
run the Arrow gold tests and the FlatBuffers suite with it, then the benches.

Status: not started.
