# Sample Person

sample.person@example.invalid | +1 555 123 4567 | github.com/sample-person

## Experience

Widget Corp, Software Engineering Intern | June 2025 to August 2025

- Built a request batching layer in Python for an internal inference service, taking p50 latency from 210 ms to 90 ms at the same load
- Wrote integration tests for the four failure modes named in the on-call runbook, and all four now fail the build when reintroduced

## Projects

Queue Depth Visualiser | 2025

- Built a terminal viewer in Rust that samples a message queue's depth at 100 Hz and renders it live
- Measured the sampler's overhead at 2 percent of one core against a queue moving 10k messages a second

Static Site Pipeline | 2024

- Built a static site generator in Python with incremental rebuilds, so editing one page rebuilds one page
- Timed a full 400 page rebuild at 3.1 seconds and an incremental one at 40 ms

Bench Logger | 2024

- Built a fixed overhead logging library in Python that batches writes off the hot path
- Compared it against the stdlib logger on the same workload and recorded the numbers in the readme

## Skills

Python, Rust, Kubernetes
