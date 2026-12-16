This is the script for the project video. The video shows what we built to a computer science student who has not taken machine learning, in under three minutes. One narrator reads it over a screen recording. Each section below gives its time range, what is on screen, and the words to read aloud. The times assume a speaking pace of about 140 words a minute. The assignment asks for at least two minutes, so do not rush.

## 1. The problem (0:00 to 0:15)

**On screen:** the web app's home page, before any question is asked.

**Narration:**

Every board game night has the same moment. Someone makes a move, someone else says that is not allowed, and the game stops while everyone digs through the rulebook. We built Board Game Arbiter to end that argument.

## 2. Demo (0:15 to 0:45)

**On screen:** the web app. Choose Catan, type the question, press "Ask the arbiter", then scroll to the Sources list under the ruling.

**Narration:**

You pick your game and ask a question in plain English. Here I am asking about Catan: I have nine cards when a seven is rolled. How many do I discard? A couple of seconds later I get a ruling. Right under it are the page and the exact sentence from the rulebook it came from. So you do not have to trust the AI. You can check.

## 3. How it works (0:45 to 1:35)

**On screen:** the architecture diagram, zoomed in on the path from Players to Amazon Bedrock and the vector bucket.

**Narration:**

Here is the trick. Chatbots write confident answers, but sometimes they make rules up. So ours is not allowed to answer from memory. First, every rulebook passage is turned into an embedding: a list of numbers that captures its meaning, so passages that mean similar things get similar numbers. Your question gets one too, and the arbiter finds the passages closest in meaning, not just the ones with matching words. Then it hands only those passages to a language model and says: answer from these, and show which ones you used. If the rulebooks do not cover the question, it says so. This pattern is called retrieval-augmented generation, and a lot of real AI products work this way.

## 4. A real system, not just a demo (1:35 to 2:30)

**On screen:** the "Add a rulebook" card, then the list of model versions, then the CloudWatch dashboard for the dev environment.

**Narration:**

Around that, we built what a real product needs, all on AWS. Upload a new rulebook, and a pipeline reads it and makes it searchable. A monthly sync adds descriptive BoardGameGeek data for selected games; it is unofficial, so rulebooks remain the authority on rules. Change the AI's instructions, and the new version is tested automatically, approved by a person, and tried on ten percent of questions before everyone gets it. A dashboard watches speed, errors, and cost, and emails us when something looks wrong. There are two full copies, one for testing and one for users, so an experiment never breaks the real thing.

We also got to use tools beyond our classes, like S3 Vectors for the search, Amplify for the website, and Secrets Manager for passwords.

## 5. Close (2:30 to 2:45)

**On screen:** the whole architecture diagram.

**Narration:**

Four of us built this as a class project, and it costs less than a cent per question. That is Board Game Arbiter: ask the question, get the ruling, read the rule.

## Before recording

- The dev environment is deployed, and the Catan rulebook is indexed. The [infra README](../infra/README.md) explains how to deploy and how to open the dashboard.
- The demo question returns a ruling with sources. Try it on the dev site first.
- The [model README](../model/README.md) explains how to list model versions for section 4.
- [architecture.drawio.svg](architecture.drawio.svg) is open in a viewer that can zoom. [architecture.md](architecture.md) explains each part, and [price-estimate.md](price-estimate.md) has the cost figures.
