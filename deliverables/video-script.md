This is the script for the project video. The video explains Board Game Arbiter to a computer science student who has not taken machine learning. One narrator reads it over a screen recording. Each section below gives its time range, what is on screen, and the words to read aloud. The times assume a speaking pace of about 140 words a minute.

## 1. The problem (0:00 to 0:25)

**On screen:** the web app's home page, before any question is asked.

**Narration:**

Every board game night has the same moment. Someone makes a move, someone else says it is not allowed, and the game stops while people dig through the rulebook. Board Game Arbiter settles it. You ask a rules question in plain English, and it answers with a ruling and shows the rulebook passage the ruling came from.

## 2. Demo (0:25 to 1:00)

**On screen:** the web app. Choose Catan, type the question, press "Ask the arbiter", then scroll to the Sources list under the ruling.

**Narration:**

Here is the web app. I pick Catan and ask: I have nine resource cards when a seven is rolled. How many do I discard? A moment later the ruling comes back. Under it is the list of sources: the rulebook's title, the page number, and the sentence the ruling relied on. When the rulebooks do not cover a question, the arbiter says so instead of guessing. The rest of this video is how that works.

## 3. How an answer is made (1:00 to 2:00)

**On screen:** the architecture diagram, zoomed in on the path from Players through API Gateway to Amazon Bedrock and the vector bucket.

**Narration:**

A language model, the kind of program behind chatbots, writes fluent text, but it can invent rules that sound right. So we never let it answer from memory. We use retrieval-augmented generation: look up the relevant text first, then have the model answer from only that text.

The lookup works on meaning, not keywords. A second model turns each rulebook passage into a long list of numbers, called an embedding, so that passages with similar meaning get similar numbers. A vector database stores those lists and finds the nearest ones. A question is turned into numbers the same way, and the closest passages go to the language model along with the question.

Amplify hosts the website, and API Gateway receives its requests. A Lambda, a function that runs only when called, does the search and calls Amazon Bedrock, the service that runs both models.

## 4. How a rulebook gets in (2:00 to 2:30)

**On screen:** the "Add a rulebook" card with a PDF chosen, then the diagram's upload path from the data bucket to the vector bucket.

**Narration:**

Rulebooks get in through the same app. You upload a PDF, and it lands in Amazon S3, which is AWS's file storage. That starts a workflow in Step Functions, a service that runs steps in order. One Lambda pulls the text out and cuts it into passages. A queue then hands the job to a second Lambda, which makes the embeddings and saves them in the vector database. When the workflow finishes, the arbiter can cite the new rulebook.

## 5. Changing the model safely (2:30 to 3:25)

**On screen:** the diagram's rollout path from GitHub Actions to AppConfig, then the list of model versions with one waiting for approval.

**Narration:**

The part we are proudest of is how we change the model. A small edit to the instructions we give it can make every answer worse, so a new version never goes straight to users. Each version is saved in SageMaker Model Registry, which is a catalog of model versions. An automated evaluation asks it a fixed set of questions and scores the answers. A version that scores too low is rejected, and one that passes waits for a person to approve it.

Then comes a canary release. The new version gets ten percent of real questions for two hours, while alarms watch for errors and slow answers. If an alarm fires, all traffic goes back to the old version automatically. If none does, the new version takes over.

## 6. Watching it, and keeping dev apart from prod (3:25 to 4:05)

**On screen:** the CloudWatch dashboard for the dev environment, scrolling through its sections.

**Narration:**

Once it is running, we watch it on a dashboard in CloudWatch, AWS's monitoring service. It shows how long answers take and how often the arbiter finds no ruling, and it emails the teammate responsible when errors, slow answers, or spending cross a limit.

We also run two full copies of the system: a dev copy for trying changes and a prod copy for users. They live in separate AWS accounts, so a mistake in one cannot touch the other. Both are written as Terraform code, and GitHub deploys them when a change is merged.

## 7. Cost, scale, and close (4:05 to 4:30)

**On screen:** the whole architecture diagram.

**Narration:**

There is no server here that we keep running. Almost every part is billed per use, so the system costs very little while it is idle, and a hundred-dollar monthly budget alerts us if spending climbs. The architecture document describes how we would change it to serve many users. That is Board Game Arbiter: ask the question, get the ruling, read the rule.

## Before recording

- The dev environment is deployed, and the Catan rulebook is indexed. The [infra README](../infra/README.md) explains how to deploy and how to open the dashboard.
- The demo question returns a ruling with sources. Try it on the dev site first.
- A model version is waiting for approval, so section 5 has something to show. The [model README](../model/README.md) explains how to list and approve versions.
- [architecture.drawio.svg](architecture.drawio.svg) is open in a viewer that can zoom. [architecture.md](architecture.md) explains each part in more detail.
