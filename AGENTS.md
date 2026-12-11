This repo is Board Game Arbiter, a class project that answers board game rules questions with citations from the rulebooks. It runs on AWS and is built by four roles: the platform engineer, the model engineer, the data engineer, and the frontend engineer.

# Keep the Docs Current

A change is done when every doc that describes the code you touched still matches it. Before you finish, find each folder you changed in the list below, read every doc it names, and fix anything your change made wrong. When a change makes nothing in a doc wrong, leave that doc as it is.

- infra/ and .github/workflows/: infra/README.md
- model/: model/README.md
- data_pipeline/: data_pipeline/README.md
- api/: api/openapi.yaml and api/README.md
- frontend/: frontend/README.md
- evaluation/: evaluation/README.md

Also search every doc for the names of the files, commands, and settings you changed, since other folders' docs mention them too.

The deliverables describe the whole system, so check them too whenever a change alters what the system does, how its parts connect, or what it costs. deliverables/architecture.md and deliverables/architecture.drawio.svg cover the parts and how they connect, deliverables/price-estimate.md covers cost, and deliverables/abstract.md and deliverables/video-script.md cover what the system does.

Tell the person you are working with before you change any doc. Name each doc and say in a sentence what will change in it and why, so they know their work touches the docs and can stop you if it should not. List the same doc changes again in your final summary and in the pull request description, so teammates who review it see them too.

deliverables/README.md is the assignment checklist, copied from the professor's slide. Keep its wording exactly as it is.

deliverables/architecture.drawio.svg is the architecture diagram: an SVG picture with the draw.io diagram stored inside it. Update it in the same pull request whenever a change adds, removes, renames, or reconnects a part of the system, and keep each cell's id so the diff shows only what changed. People can open it in the draw.io desktop app or the VS Code extension and save it there. Agents use the draw.io desktop app from the command line: export the diagram to plain XML in a temporary folder outside the repo, edit that XML, then export it back over the SVG. To look at the result, export a PNG the same way with --format png to a temporary file. In bash on macOS (on Linux the command is drawio):

```bash
DRAWIO="/Applications/draw.io.app/Contents/MacOS/draw.io"
"$DRAWIO" --export --format xml --uncompressed --output /tmp/architecture.drawio deliverables/architecture.drawio.svg
"$DRAWIO" --export --format svg --embed-diagram --uncompressed --optimize-svg --border 10 --output deliverables/architecture.drawio.svg /tmp/architecture.drawio
```

In PowerShell on Windows:

```powershell
$DRAWIO = "C:\Program Files\draw.io\draw.io.exe"
& $DRAWIO --export --format xml --uncompressed --output "$env:TEMP\architecture.drawio" deliverables/architecture.drawio.svg
& $DRAWIO --export --format svg --embed-diagram --uncompressed --optimize-svg --border 10 --output deliverables/architecture.drawio.svg "$env:TEMP\architecture.drawio"
```

Install the app with `brew install --cask drawio` on macOS or `winget install JGraph.Draw` on Windows. If you can't run it, tell the person you are working with and say in the pull request that the diagram needs an update.

# Where Facts Live

Each fact lives in one place. The code and the folder READMEs are the source for how things work, such as commands, settings, model IDs, and file names. The deliverables explain the system to graders and to a computer science student who has not taken machine learning, and they link to the READMEs for details instead of copying them. When a doc and the code disagree, the code is right, so fix the doc.

deliverables/architecture.md also explains how we would change the architecture to support many users. deliverables/price-estimate.md links an AWS pricing page for every number.

Infrastructure decisions go in the Decision Log at the bottom of infra/README.md, each with a short reason. It holds permanent decisions only.

Open questions and to-dos go in GitHub Issues, not in docs or code comments. When a doc or comment needs to mention one, link the issue.

# How We Work

Write in plain language and full sentences. In deliverables/, explain each machine learning or AWS term the first time it appears. The repo is public, so write role names instead of people's names in anything you add. Some existing docs and code comments in model/ and data_pipeline/ still name teammates; leave those to their owners.

The team uses both bash and PowerShell, so write every command in a doc for both. When a command works the same in both shells, write it once, on one line. When it differs, such as setting a variable or copying a file, give a bash version and a PowerShell version, each labeled. Write test commands to run from the repository root, the same way the deploy workflow runs them.

infra/setup.sh and infra/setup.ps1 do the same thing, and so do infra/full-teardown.sh and infra/full-teardown.ps1. Change both versions of a script in the same commit.

Each folder has an owner. infra/ and .github/ belong to the platform engineer, except that each service's file in infra/modules/app/ belongs to the role that owns that service. model/ belongs to the model engineer. data_pipeline/ belongs to the data engineer. frontend/, api/, and evaluation/ belong to the frontend engineer. When a change reaches into another role's folder, say so in the pull request so that person can review it.

The dev branch is for the dev environment, and the main branch is for the prod environment. Commit only to feature branches, never directly to dev or main. Make every change on a feature branch and open a pull request to merge it into dev, which deploys it to the dev account. To release to production, open a pull request from dev into main, which deploys it to the prod account.

Make atomic commits: each commit holds one logical change, together with the doc updates that change made necessary. Write commit messages in the Conventional Commits style (https://www.conventionalcommits.org/en/v1.0.0/): a type such as feat, fix, docs, ci, or refactor, a scope naming the folder the change is in, and a short description, such as `docs(infra): reword Decision 22`.
