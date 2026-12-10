# Pixi Bootstrap

A script that can be used as the shebang of a script to bootstrap [pixi](https://pixi.prefix.dev) and a project-defined pixi environment for the script to execute in.

## Usage

1. Either copy this script into your project, or include this repo as a submodule. 
2. Add a `pixi.toml` file (see [pixi.toml](https://pixi.prefix.dev/docs/pixi.toml.html) for details) to your project that defines the tools and versions you want to be available for your project tools.
3. Write callable scripts that use a specialized shebang to point to this script so it auto-bootstraps the pixi environment your `pixi.toml` describes.
4. Optionally, commit the `pixi.lock` file to your project as well.

To enter the environment in an interactive shell, run `pixi-bs path/to/project-dir bash` (or replace `bash` with your preferred shell).

Example shebang:
```ruby
#!/usr/bin/env -S bash -c 'd=$(dirname "$(readlink -e -- "$0")"); exec "$d/foo/pixi-bs" "$d/..#default" ruby "$0" "$@"'

# ... ruby code here ....
```

### Agents

An `.agents/skills/pixi-bs/SKILL.md` is available in this repo to assist in making automated use of this tool.

### Details

In the example shebang line:
```
```text
#!/usr/bin/env -S bash -c 'd=$(dirname "$(readlink -e -- "$0")"); exec "$d/foo/pixi-bs" "$d/..#default" ruby "$0" "$@"'
```

The shebang is using `env -S` so it will split on whitespace rather than treating everything as a single command (effectively quoting the rest of the line as a single command to run). This does require a new enough version of `env`, but it's extremely uncommon that an `env` that's too old would still be in use.

Next, we need to do some path parsing logic. But shebang lines support very limited syntax, not even as complete as POSIX shell syntax, so we call `bash` to get a more complete shell for the rest of the shebang line. All arguments passed to the script, including the `$0` of the script name, are automatically added to the `bash -c` call so they show up as `$0..n` within the `bash -c` command.

Within the bash command, we need to specify some paths relative to the script being called that holds this shebang line. That means resolving the dirname of the script being called. Standard shell scripting technique is to use the `$0` argument, which is the exact pathed name of the script how it was called on the command line, to resolve it relative to the current working directory. `readlink -e` resolves it to an absolute path along with any symlinks so relative pathing from the script that was called is applied regardless of whether the script as called via a symlink to it that's located in an unrelated location. 

We call `exec` within the `bash -c` so that the actual `pixi-bs` script call takes over the `bash -c` process rather than nesting as a child process of it. We call the `pixi-bs` using the path relative to our script containing the shebang.

The arguments to `pixi-bs` are then:
- The project directory (`$d/..` here), optionally followed by `#NAME` for selecting a named environment in the pixi.toml.
- The interpreter command to run
- The arguments to the interpreter.

The arguments we pass to the interpreter need to include our outer script name again (`$0`), as well as all the arguments passed to the script. Since we're passing the script to an interpreter, it skips the shebang in the script and avoids a loop on processing the shebang line again. The interpreter will read/run our file and pass all the CLI arguments to it as expected.

Pixi activates one named environment per invocation. To combine tools, define a named environment with multiple features in `pixi.toml` and select that name. Nested calls skip activation only when both the resolved project directory and environment name match.

**WARNING:** Shebangs can be limited to as few as 128 characters in some some cases, so be extremely concise.

The `pixi-bs` script runs the bootstrapping to make sure we have the pixi binary, and then to activate the `pixi.toml` environment from the project root that was passed as the first argument to the script. It then re-execs as the interpreter command within the pixi environment, so the `ruby` interpreter command here ends up being run within the pixi environment and takes over the `pixi-bs` process. Since `pixi-bs` took over the `bash -c` process, the `ruby` ends up as the direct shebang line process.

Pixi supports multiple named environments in a single `pixi.toml` file, and the `pixi-bs` script allows you to select which of the named environments to use by adding a `#NAME` to the end of the project directory path. If not specified, `default` (the pixi default when no named environment is specified) is used. Which also means that including `#default` and leaving it off entirely are equivalent. This does also mean though that the project "path" has to be quoted so that the `#NAME` part isn't interpreted as a trailing shell comment.

#### Nested Environments

When using this `pixi-bs` script as the shebang, some of the scripts may be callable directly, which requires the shebang, as well as callable from other scripts. Those other scripts also need the shebang, which results in one shebang script being called from another shebang script. This is a likely and expected use case.

Each shebang is effectively specifying the pixi environment it needs. Nesting the environments is perfectly fine since pixi implements the "environments" by setting up an environment folder with the specified tools, then prepending it to the system `PATH` within the subshell. If a different tool version is specified by a nested environment, it will be found first in the `PATH`, and otherwise it's purely additive. \
There's a small overhead expense to this "activation" of an environment though, which can accumulate quickly if you're calling a script with a pixi-bs shebang a lot in a tightly loop and/or parallel. 

The most common case would have the script doing the calling and the script being called using a shebang that points to the same pixi environment. The `pixi-bs` optimizes for this case because it's so common, and does an early up-front check to see if it's already in a `pixi-bs`-constructed environment and if that environment matches the one being requested. If so, it skips the "activation" and just re-execs the interpreter directly, which virtually eliminates the small overhead of re-activating. \
However, no assumptions can be made about the relationship between different environments. Regardless of whether they're in the same `pixi.toml` or not, they have to be assumed to be different and potentially conflicting. Therefore re-activation always occurs if the requested environment is not exactly the same one.

**WARNING:** You must not modify any of the `PIXI_*` environment variables `pixi-bs` supports from within a script that uses a `pixi-bs` shebang. \
Modifying these variables from within an activated pixi environment can have unexpected side-effects to begin with (i.e. the activated environment trying to change while it's in use), but it also breaks the assumption that a `pixi-bs`-activated environment can be uniquely identified by the resolved project path and environment name while active.

**NOTE:** The `pixi.toml` supports multiple named environments in a single file, with the default one being named `default`. `pixi-bs` cannot make any assumptions about the relationship between these either, and will re-activate if a different named environment is requested from the same `pixi.toml` file.

**NOTE:** It is recommended to limit how many different pixi environments your tools use/need, especially for scripts called with high frequency. The activation overhead can add up quickly. Combining environments so there are fewer but with more tools, including some that are infrequently used, will have better performance.

## Tests

This project dog-foods itself. The `tests/run.sh` makes use of the `pixi-bs` shebang and the `pixi.toml`/`pixi.lock` file in the root of the repo to run python-based tests.

Run tests by doing `./tests/run.sh`. 

Tests include unit testing, as well as some example "projects". The example projects are run with a separate isolated pixi binary and tool cache to verify they work properly.

If `pixi-bs` is failing, the dog-fooding of the test environment could start failing. Make sure host system has the minimum require Python version listed in the `pixi.toml`, and then bypass the `pixi-bs` shebang for the tests by running `bash ./tests/run.sh` (the explicit `bash` command will skip the shebang).

## Design

Pixi is the only solution available that:
- Can provide multiple independent isolated workspace environments on the same host system
- Has a wide selection of common tools
- Allows exact versions of tools or version ranges of tools to be specified
- Creates an environment that only lives as long as the shell session
- Doesn't require a prior system installation of a tool or folder
- Doesn't prevent containers or user namespace tools from being used in the resulting environment

The primary use case is for tools that a project needs in DevOps environments, but that will also need to be used on developer machines when using the project locally.

A common issue is that any tool beyond the bare minimum included in most distros adds a lot of overhead for documenting and maintaining what needs to be installed on every developer machine, and provisioned on every DevOps node. These systems may use a range of different distros, and cover a variety of ages of releases, exacerbating the maintenance nightmare. Simultaneously, the tools a project needs vary over time, and restrictions can severely hamper the quality of the tooling of a project.

The conventional solution requires picking a minimal set of common tools that do not change, and limiting all projects to assuming only those tools are already availalbe. A wider selection of tools may be picked if the development team is extremely small and/or capable and the machine variations are limited, but more frequently the tools are limited so severely that they heavily inhibit the quality of the project tooling. In the most common case, the tooling ends up restricted to bash scripts and Makefiles that are used purely as a script runner. \
Use of containers to distribute tools as-needed has helped, but the methods for running the containers have to become standardized, and significant restrictions end up being placed on the containers by the fact that different container engines have significant availability differences between distros, and the more prevelant ones (i.e. docker) are also the least functional (often the the point where they cannot be used at all for many purposes).

The alternative is to have projects self-provision/bootstrap. But this self-provisioning/bootstrapping must be extremely contained since any number of independent workspaces may also be doing this self-provisioning/bootstrapping and they must not affect each other. And all traces of the self-provisioning/bootstrapping must be removed when the workspace is cleaned up.

### Why not X?

#### Containers

Containers require a heavy duty container engine to be installed on the host system already. While this is often already necessary and therefore not a major limitation, the specific container engine that is installed plays a significant role. Docker for example is so limited in what it's capable of, it's often entirely unable to be used at all for many purposes. While Podman is effectively unavailable on most Debian-based distros.

The need to cater to these differences in container engines also requires the project tooling to be more expansive so it can handle the differences, and introduces the need for the project tooling itself to be capable of dynamically determining the system state/type and making decisions about how to run the containers. The use of containers effectively moves from being a common tool that can be leveraged, to being a tool that requires its own project-specific tooling in order to be used at all.

Additionally, it's not uncommon for projects to create container images as an artifact. Creating container images from within containers is complex, and often suffers significant performance penalties.

Furthermore, CI infrastructure like GitHub Actions and similar may already default to wrapping the actions within containers. So using a container to provide the tools ends up with a tool container inside an environment isolation container.

Lastly, containers do well to encapsulate specialized tools that need a controlled environment, or whole execution environments. When off-the-shelf CLI tools that are merely less common are needed, the overhead and complexity of using a one-shot container to run them becomes excessive.

Containers primarily work well when they're a single layer with no nesting, and tooling can be provided for automating running them as needed. They end up with large overhead when they're needed for individual off-the-shelf tools that are relatively simple though.

#### VMs

The solution is often too heavyweight for the problem. MicroVMs help reduce the overhead, but aren't well standardized for use outside DevOps CI environments. Tooling for running VMs to execute workloads for projects on a developer machine require specialized VM-format-specific tooling, and encounter extensive automation requirements for starting, stopping, maintaining, and interacting with the VMs, all which require their own tooling as well.

Furthermore, CI infrastructure is often already running within VMs, which adds significant performance penalties for VM-in-VM, if it's even supported.

Lastly, VMs are a very poor choice if you just need some less-common off-the-shelf CLI tools. An entire VM environment for the specific project has to be separately maintained with all the tools in it.

VMs primarily work well when a whole system needs to be automated, which is rarely the case for project tooling outside specific circumstances.

#### Nix

Nix has a lot of tools available, and the list is even larger when flakes are used. However, Nix can only be used if it's pre-installed natively on the host system already. And maintaining that installation on the host system has horrendous workflow problems.

Technically `nix-portable` exists as a statically compiled binary that can be used without installation. It requires only flakes to be used, which isn't a huge hurdle since that just means you pin the nixpkgs explicitly in the project's `flake.nix` rather than relying on the host system's nixpkgs channel configuration.  It effectively uses the `local-store` setting of nix to specify where it puts the nix store. \
The main problem though is the fact that for deterministic builds, nix has to hardcode the absolute path to package dependencies in the nix store. Which requires a known absolute path to the nix store, or compiling the entire nix store world from scratch when initializing a nix store in a different location (assuming you patched the nix tools to even allow a different nix store absolute path root to be used, it currently doesn't even support that). The `local-store` setting works around this by using `bwrap` or `proot` to create a user namespace that allows bind mounting to the hardcoded `/nix/store` path only for the wrapped process and when not running as root. This use of `bwrap` or `proot` uses a single UID user namespace, which makes it impossible to run rootless containers from within it. \
In summary, the only available solution for nix not being installed as on the host system as multi-user already requires solutions that break all rootless container engines, `bwrap`, `proot`, and similar tools.

Nix on a non-NixOS host system also has an extremely poor workflow experience when installing and trying to maintain it as well. The experience was so bad for so long, it lead to the Determinate Nix company writing their own installer completely from scratch. The official nix installer remained so brittle and frequently broken that the Determine Nix rewrite was forked to create a new psuedo-official installer instead of trying to fix the original. And was the only working installer for a few years of Nix releases while the official installer was completely broken and couldn't install any of the new Nix releases for a concerningly long time. \
The initial installation is a huge amount of opinionated logic from all the installers, and unfortunately has lots of poorly documented footguns, if it works at all, and the reworked installers have strongly opinionated choices that often fail without recourse for whole classes of system types. \
To this day, all installers are also very brittle at upgrading nix, something that does have to happen occasionally. In most cases the only working solution is to completely uninstall nix and wipe the store, then re-install from scratch. And uninstalling using the installers is often even more brittle than upgrading nix, so it requires manually doing everything with little to no documentation.

Lastly, nix packages are mostly a single version of the tool, and it's extremely hard or impossible to select specific tool versions. When using the largest package source, nixpkgs, you generally have to use the versions from a single point in time of the collected set. Attempting to get a specific version of a specific tool requires digging thru the git history of the nixpkgs repo to locate when your verison of interest was present, and then adding an entire second copy of the whole nixpkgs set to your project's `flake.nix`. You also then have to jump thru hoops to identify only the specific tool and it's dependencies comes from that separate second copy of nixpkgs. 

Nix installed on the host requires extensive poorly documented setup in all but the most straightforward of installation cases, and usually can't be upgraded without poorly documented manual actions to completely remove nix and install the newer version from scratch. Any solution that doesn't require this nearly unmaintainble multi-user nix install on the host system requires using tools that then prevent all rootless container engines and user namespace tools like `bwrap` and `proot` from working. Picking specific versions of tools is nigh impossible as well, you primarly only get the one version that's available in the nixpkgs set you have pinned.

#### Guix

Guix is very similar to Nix in that it suffers from the same issues with needing a hardcoded root store path, or it breaks all rootless container engines and any user namespace tools like `bwrap` and `proot`. However it also has a smaller selection of pre-packaged tools than nix, and the larger community actively suppresses information about non-free software (which is a real world necessity).

#### Homebrew/Brew

Homebrew/brew has a wide selection of tools, but the maintenance of them is poor and heavily automated with minimal testing. It's very common for tools to be automatically updated to the newest available version, with the only testing being that it builds successfully. When there are changes to run-time dependencies between versions of a packaged tool, even when it's a major version number change, the Brew automation will usually do the update and release it without verifying it even runs, resulting in broken recipes and tools until someone is able to find the time to manually fix it.

Unfortunately, the selection of tool versions is limited, and all recipes are maintained as a single set in a git repo. Installing a version of the tool that isn't simply the latest available from the HEAD of the repo requires complex configuration and setup, and manual maintenance thereafter.

It technically supports separated environments that you manually define, but the primary documented usage is as a second parallel package manager that's distro-agnostic so you can install additional packages system-wide on your host. Isolated environments are a niche feature instead.

Brew only has niche support for per-environment tool selection, and largely supports the unstable "latest" of packages that are updated automatically and minimally tested. It's unstable at best as a solution, and primarly focused on providing system wide packages only.

#### Flatpaks

Flatpaks isolate the tools they run, and require "portals" for exposing the host into the flatpak. They have to be installed "globally" on the host (can be per-user, but is still "global" for that user). Basic tools are rarely packaged as flatpaks, primarily desktop applications that need to be packaged with their own isolated dependencies are what's available instead.

#### AppImages

Suffers the same limitations, expectations, and availability problems as Flatpaks.

#### Snaps

A less mature and less adopted equivalent of Flatpaks. But also only available as root-owned global installs with no equivalent to user Flatpaks.

## References

- Pixi: https://pixi.prefix.dev