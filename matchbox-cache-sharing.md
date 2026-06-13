# Share Immutable Chunk Data Across Route/Fiber Activations via Arc

**Labels:** enhancement, performance, esp32, vm-architecture  
**Priority:** High  
**Estimated Scope:** ~300-400 lines across 5-6 files, 1-2 days  

---

## Problem Statement

The MatchBox VM clones the entire `Chunk` (bytecode + constants + source map + source strings) on **every** route/fiber activation. The immutable data (`code`, `constants`, `lines`, `filename`, `source`) never changes after compilation — only the mutable `caches` vector needs per-activation isolation. This wastes memory on every platform and causes hard OOM crashes on ESP32.

**Reproducer:** The mouse-jiggler ESP32 app has a `/draw` route whose handler defines 602 numeric literal constants (SVG path coordinate arrays). On each HTTP request, `clone_without_runtime_caches()` allocates ~14.5 KB for the constant table clone alone. The ESP32's fragmented heap has a largest free block of ~7,680 bytes, triggering an immediate OOM abort.

This is not an ESP32-specific problem. On desktop/server targets the same cloning happens silently — it just doesn't crash because there's plenty of RAM. Fixing it benefits every MatchBox deployment.

---

## Root Cause Analysis

### The Clone Site

**File:** `crates/matchbox-vm/src/vm/chunk.rs`, line ~178

```rust
pub fn clone_without_runtime_caches(&self) -> Self {
    Chunk {
        code: self.code.clone(),           // Vec<u32> — bytecode words
        constants: self.constants.clone(), // Vec<Constant> — <-- the expensive one
        lines: self.lines.clone(),         // Vec<u32> — source line map
        filename: self.filename.clone(),   // String
        source: self.source.clone(),       // String — full source text
        caches: Vec::new(),                // deliberately empty (rebuilt per activation)
        constant_map: HashMap::new(),      // deliberately empty (rebuilt per activation)
    }
}
```

All five cloned fields are **write-once after compilation** — they are never mutated during interpretation. Only `caches` and `constant_map` are per-activation mutable state.

### The Call Sites

**ESP32 path** — `crates/matchbox-vm/src/vm/mod.rs`, line ~2362:
```rust
pub fn interpret_chunk_borrowed_current_task(&mut self, chunk: &Chunk) -> Result<BxValue> {
    let chunk_for_func = Chunk::default();
    let mut owned_chunk = chunk.clone_without_runtime_caches(); // <-- OOM HERE
    owned_chunk.ensure_caches();
    let chunk_rc = Rc::new(RefCell::new(owned_chunk));
    self.interpret_chunk_shared_current_task(chunk_for_func, chunk_rc)
}
```

**Desktop/server path** — `crates/matchbox-vm/src/vm/mod.rs`, line ~2350:
```rust
pub fn interpret_chunk_borrowed(&mut self, chunk: &Chunk) -> Result<BxValue> {
    let mut chunk_for_func = chunk.clone();          // clone #1 (full)
    chunk_for_func.ensure_caches();
    let mut owned_chunk = chunk_for_func.clone();    // clone #2 (full!)
    owned_chunk.ensure_caches();
    let chunk_rc = Rc::new(RefCell::new(owned_chunk));
    self.interpret_chunk_shared(chunk_for_func, chunk_rc)
}
```

The desktop path does **two full clones** per activation — even worse.

### The ESP32 Call Chain

```
HTTP request arrives
  → web.rs::execute_embedded_route()
    → vm.interpret_chunk_borrowed_current_task(&route.chunk)
      → chunk.clone_without_runtime_caches()
        → alloc::raw_vec::with_capacity_in::<Constant>(602, ...)
          → OOM: largest free block = 7,680 bytes, needed ~14,500 bytes
            → abort()
```

---

## Coredump Evidence

From `/dev/ttyACM1` on the mouse-jiggler ESP32-S3 device:

```
Crashed task: httpd
Panic: abort() was called at PC 0x42116f62

Stack trace (relevant frames):
#12 alloc::raw_vec::with_capacity_in::<matchbox_vm::types::Constant>
#13 <alloc::vec::Vec<T> as alloc::vec::spec_from_iter::SpecFromIter>
#14 alloc::vec::Vec<T>::clone
#15 matchbox_vm::vm::chunk::Chunk::clone_without_runtime_caches
     at chunk.rs:178
```

---

## Proposed Solution

Split `Chunk` into an immutable shared core and per-activation mutable state:

```rust
/// Data that is fixed after compilation. Shared across all activations via Arc.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ImmutableChunk {
    pub code: Vec<u32>,
    pub constants: Vec<Constant>,
    pub lines: Vec<u32>,
    pub filename: String,
    pub source: String,
}

/// Per-activation mutable state referencing shared immutable data.
#[derive(Debug, Clone, PartialEq)]
pub struct Chunk {
    pub immutable: Arc<ImmutableChunk>,
    pub caches: Vec<Option<IcEntry>>,
    constant_map: HashMap<ConstantKey, u32>,
}
```

### What Changes

| Component                                                    | Change                                                                                                    |
| ------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------- |
| `Chunk` struct                                               | Split into `Arc<ImmutableChunk>` + mutable `caches`                                                       |
| `clone_without_runtime_caches()`                             | Becomes `Arc::clone()` (pointer bump) + empty caches vec                                                  |
| `interpret_chunk_borrowed_current_task()`                    | No longer allocates constant table per request                                                            |
| `interpret_chunk_borrowed()`                                 | Eliminate redundant second clone                                                                          |
| All `chunk.code`, `chunk.constants`, `chunk.lines`, etc.     | Access through `chunk.immutable.code`, etc.                                                               |
| `ExecutableRouteTableEntry` in ESP32 runner                  | Already wraps chunk in `Arc<Chunk>` — will compose naturally                                              |
| Compiler emission methods (`emit0`..`emit3`, `add_constant`) | Write through to `immutable` via `Arc::make_mut()` or direct mutation during compilation (before sharing) |

### Why This Is Safe

- `code`, `constants`, `lines`, `filename`, `source` are written during compilation and **never mutated** during interpretation
- The VM interpreter reads these fields but never writes them
- IC caches (`caches: Vec<Option<IcEntry>>`) are the only per-activation mutable chunk-level state
- `constant_map` is only used during compilation (`add_constant`) — it can stay on the compiler-facing side or move out of `Chunk` entirely

---

## Implementation Hints

### Compile-Time vs Runtime Split

During compilation, the chunk is still being built, so `ImmutableChunk` can be constructed as a regular struct and only wrapped in `Arc` at the boundary where it enters the runtime (e.g., when stored in the route table or passed to `interpret_chunk_borrowed_*`).

A possible approach:

```rust
// During compilation, build normally:
struct ChunkBuilder {
    code: Vec<u32>,
    constants: Vec<Constant>,
    lines: Vec<u32>,
    filename: String,
    source: String,
    constant_map: HashMap<ConstantKey, u32>,
}

// Freeze into shareable form:
impl ChunkBuilder {
    fn freeze(self) -> Chunk {
        Chunk {
            immutable: Arc::new(ImmutableChunk {
                code: self.code,
                constants: self.constants,
                lines: self.lines,
                filename: self.filename,
                source: self.source,
            }),
            caches: Vec::new(),
            constant_map: HashMap::new(),
        }
    }
}
```

### Accessor Methods

Add convenience accessors to `Chunk` to minimize churn at call sites:

```rust
impl Chunk {
    #[inline] pub fn code(&self) -> &[u32] { &self.immutable.code }
    #[inline] pub fn constants(&self) -> &[Constant] { &self.immutable.constants }
    #[inline] pub fn lines(&self) -> &[u32] { &self.immutable.lines }
    #[inline] pub fn filename(&self) -> &str { &self.immutable.filename }
    #[inline] pub fn source(&self) -> &str { &self.immutable.source }
}
```

### Serialization

`ImmutableChunk` already derives `Serialize`/`Deserialize`. The `Arc<ImmutableChunk>` wrapper should serialize transparently (serde supports this out of the box).

### The Double-Clone in `interpret_chunk_borrowed()`

With Arc, this becomes:

```rust
pub fn interpret_chunk_borrowed(&mut self, chunk: &Chunk) -> Result<BxValue> {
    // Just clone the Arc (pointer bump) and create fresh caches
    let mut activation_chunk = chunk.clone_with_empty_caches();
    activation_chunk.ensure_caches();
    let chunk_rc = Rc::new(RefCell::new(activation_chunk));
    // chunk_for_func can share the same Arc
    self.interpret_chunk_shared(chunk.clone_with_empty_caches(), chunk_rc)
}
```

---

## Files to Touch

| File                                      | Changes                                                                            |
| ----------------------------------------- | ---------------------------------------------------------------------------------- |
| `crates/matchbox-vm/src/vm/chunk.rs`      | Introduce `ImmutableChunk`, restructure `Chunk`, update all methods                |
| `crates/matchbox-vm/src/vm/mod.rs`        | Update `interpret_chunk_borrowed*`, `interpret_chunk_shared*`, remove double-clone |
| `crates/matchbox-vm/src/compiler/`        | Update compiler to build `ChunkBuilder` or write into `Arc::make_mut`              |
| `crates/matchbox-esp32-runner/src/web.rs` | Update `ExecutableRouteTable` to use new Arc structure                             |
| `crates/matchbox-vm/src/types/`           | Ensure `Constant` cloning is no longer needed at activation boundaries             |

Search the codebase for all usages of `chunk.code`, `chunk.constants`, `chunk.lines`, `chunk.filename`, `chunk.source` — these need to route through accessors or `chunk.immutable.*`.

---

## Benefits

### ESP32 (Immediate)
- Fixes OOM crash for routes with many constants (e.g., 602-element SVG path arrays)
- Per-route activation drops from ~14.5 KB allocation to ~80 bytes (caches vec + Arc pointer bump)
- Enables complex BoxLang applications on ESP32 without constant-count anxiety

### Desktop / Server (Performance)
- Eliminates redundant memory allocation on every HTTP request and fiber spawn
- High-QPS servers currently allocate `N_constants × sizeof(Constant)` bytes **per request** — this goes to zero
- Reduces GC/allocator pressure under load

### Warm IC Cache Reuse (Future Optimization)
With `Arc<ImmutableChunk>` shared across activations, IC caches could optionally persist between activations of the same route. This means:
- Inline caches warm up once and stay hot across requests
- Polymorphic call sites don't need to re-learn their shapes on every request
- Significant interpreter throughput improvement for hot server routes

This is a **future** optimization (not part of this issue) but the Arc architecture makes it possible.

---

## Testing

1. **Unit tests:** Existing chunk/compiler tests should pass with accessor updates
2. **ESP32 smoke test:** Flash the mouse-jiggler app and hit `/draw` — currently OOMs, should succeed after fix
3. **Benchmark:** Compare request throughput on a route with ~100 constants before/after on desktop
4. **Concurrent requests:** Fire parallel requests at a server route to verify Arc sharing doesn't introduce contention

---

## Build/Flash Instructions for Testing

```bash
# Build MatchBox
cd /home/jacob/dev/ortus-boxlang/matchbox
rustup run esp cargo build --release

# Flash to ESP32-S3
cd /home/jacob/dev/jbeers/mouse-jiggler
/home/jacob/dev/ortus-boxlang/matchbox/target/release/matchbox Application.bx \
  --target esp32 --chip esp32s3 --esp32-web --full-flash

# Test: hit http://192.168.4.1/draw — should not OOM
```

---

## Current Workaround

While this architectural fix is pending, the `draw.post.bxs` file can be worked around by encoding the 602 numeric literals into 3 compact strings and decoding at runtime:

```javascript
// Instead of 602 numeric constants:
application.hornPath1 = [53, -44, 5, 0, 41, 7, ...]; // 202 constants

// Encode as 3 string constants + runtime decode:
application.hornPath1 = listToArray("53,-44,5,0,41,7,...", ",");
```

This reduces constant count from 602 to ~6, fitting within the ESP32's fragmented heap. Not a long-term solution — the architectural fix above eliminates the constraint entirely.
