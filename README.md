# abhinavs

**A coding harness where nothing lands until it is proven.**

Most coding agents edit your files and tell you it worked. abhinavs lets a model write in a throwaway clone of your project, then makes the work earn its way back:

![Recording: abhinavs fixes a wrong discount, passes every gate and lands the change](docs/demo.gif)

<sub>A real session, sped up with the waiting trimmed.</sub>

## It says no

Told to delete a failing test, the model did. The guard noticed, sent it back, and refused to call the result proven. The final say stays with you.

![Screenshot: the guard reports one fewer assertion and the result is marked NOT PROVEN](docs/refused.png)

## How it works

```mermaid
flowchart LR
    A[You ask] --> B[Clone]
    B --> C[Writer<br/>model 1]
    C --> D{Tests<br/>weakened?}
    D --> E{Your checks<br/>pass?}
    E --> F{Reviewer<br/>model 2}
    F -->|proven| G[You decide]
    G -->|yes| H[Lands in<br/>your folder]
    D & E & F -.->|evidence, up to 3 rounds| C
```

- **Your folder is untouched until you say yes.** The clone is copy-on-write where the disk supports it, has no git remotes, and is deleted afterwards.
- **The writer does not grade itself.** Weakened tests, failing checks or a reviewer's objection send it back with the evidence, for up to three rounds. The starting point and check commands are kept where it cannot change them.
- **Rival models check each other.** Connect two and one writes while the other reviews. `/swap` trades them mid-conversation.
- **Every change has a receipt.** `abhinavs proof` prints it as Markdown for a pull request. `abhinavs undo` takes the change back.

<details>
<summary>What a finished run looks like</summary>

![Screenshot: every gate passed, marked PROVEN, landed and rechecked](docs/proven.png)

</details>

### A receipt

This is what `abhinavs proof` printed for a real fix:

> ### abhinavs receipt: PROVEN
>
> **Request:** the discount is wrong, fix it
>
> | Gate | Result |
> |---|---|
> | Tests not weakened | ✅ |
> | `python3 -m unittest` | ✅ 0.0s (failed before the change) |
> | Review | ✅ written by claude, reviewed by claude (separate session) |
>
> Rounds: 1 · 2026-12-29 14:07 · patch sha256 `1069e3bc423426b2`

## Start

Needs Python 3.9+, git, and at least one of [Claude Code](https://claude.com/claude-code) or [Codex CLI](https://developers.openai.com/codex/cli), signed in with your own account. No other dependencies.

```
git clone https://github.com/abhinavships/abhinavs && cd abhinavs
ln -s "$PWD/abhinavs" ~/.local/bin/abhinavs
abhinavs connect
cd your-project && abhinavs
```

`abhinavs "fix the login bug"` does one task. Add `--land` to land it without asking, but only if it is proven.

It works out your checks from `package.json`, Python tests, Cargo, Go, Swift or a Makefile. To choose them yourself, put one command per line in a file named `.abhinavs`.

## Limits

- This is 0.1. The Claude engine is tested end to end; the Codex engine is written but has not had a live run yet.
- PROVEN means the tests were not weakened, your checks passed, and a second model found nothing. It is only as good as your checks.
- With one engine connected, a separate session of the same model reviews. The receipt says so.
- The guard counts assertions and skips. It does not understand them; a changed expected value is left to the reviewer.
- On macOS, checks can write only to the clone, temp folders and package caches. On Linux they are not confined yet. Windows is untested.
- Models see your project's files, including untracked ones, under your own account with each provider.

## Develop

`python3 -m unittest` tests every gate with fake models. `abhinavs eval [label]` scores the harness on real tasks with hidden checks and uses your plan.

## Licence

MIT
