---
name: pixi-bs
description: Add pixi-bs shebangs and Pixi environments to new or existing projects. Use when asked to bootstrap a script's interpreter and tools from a project's pixi.toml.
---

# Use pixi-bs in a project

Use `pixi-bs` as a script's shebang launcher when its interpreter or tools must
come from a project-defined Pixi environment. The script runs from the caller's
working directory.

## Implement

1. Inspect the project, its existing `pixi.toml`, `pixi.lock`, scripts, and test
   conventions. Identify the interpreter and tools the requested script needs.
   Preserve existing manifest entries and avoid changing unrelated scripts.
2. Locate an existing executable `pixi-bs` in the project. If absent, ask the
   user how to add it, such as copying the script or adding
   [pixi-bootstrap](https://github.com/mtalexan/pixi-bootstrap) as a submodule.
   Do not replace an existing launcher or add a submodule without approval.
3. Add or update the project root's `pixi.toml`. Declare the interpreter and
   required tools in its default environment, or select an existing named
   environment. Use version constraints appropriate to the user's requirements
   and include the target platforms. Pixi runs one named environment at a time.
   To combine tool sets, define one environment containing multiple features.
4. Put a shebang on each directly executable script. Resolve the real script
   directory with `readlink -e`, then use paths relative to that directory for
   both `pixi-bs` and the project root. Pass the interpreter, `"$0"`, and
   `"$@"` to `pixi-bs`. Do not change directory before running the script.
5. Mark the script executable. Run it directly from outside the project root
   and verify its interpreter, tools, working directory, arguments, and exit
   status. Add focused tests using the project's existing test framework.

For a root-level `pixi-bs`, root-level `pixi.toml`, and a Bash script in
`scripts/`, the shebang is:

```bash
#!/usr/bin/env -S bash -c 'd=$(dirname "$(readlink -e -- "$0")"); exec "$d/../pixi-bs" "$d/.." bash "$0" "$@"'
```

For a named environment, replace `"$d/.."` with `"$d/..#tools"`. A trailing
slash before `#` is equivalent. Environment names are lowercase and the `#`
character is reserved as the separator. Keep the project argument quoted.
Adjust the relative paths and interpreter for the actual project layout.

With `bash -c` and no placeholder after the command string, `$0` is the
script path and `"$@"` contains its arguments. The interpreter receives the
script path explicitly and reads the shebang as a comment.

## Constraints

- The bootstrap targets Linux and requires Bash, GNU `env -S`, `readlink`,
  `flock`, `tar`, `sha256sum`, and either `curl` or `wget`. First use needs
  network access unless the binary and packages are already cached.
- The project directory must be writable. Pixi stores the workspace
  environment in the project and may create or update `pixi.lock`.
- `PIXI_VERSION` selects the downloaded Pixi release. `PIXI_URL` selects its
  release URL root. `PIXI_BIN_CACHE` selects an absolute binary-cache path.
  `PIXI_CACHE_DIR` selects Pixi's shared package cache.
- Nested calls reuse an activation only when the resolved project directory and
  environment name both match. Different environments are activated on top
  of the inherited process environment. Parent state remains unchanged after
  the child exits. Do not modify the private `_PIXI_BS_ACTIVE_ENVIRONMENT`
  variable or Pixi configuration variables inside an activated script.
- Kernel shebang length limits vary. Keep the line short and test it on the
  intended target.
- For network tests, isolate the binary and package caches in temporary
  directories. Verify actual tool paths and output, and test both successful
  and expected failure cases.
