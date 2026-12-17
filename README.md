Board Game Arbiter answers board game rules questions and cites the rulebook passages it used. Players ask in a web app, and a retrieval-augmented generation (RAG) system on AWS answers them: it searches the rulebooks for relevant passages, then has a language model write a ruling from those passages.

The assignment's deliverables, including the architecture, price estimate, abstract, and video script, are in [deliverables/](deliverables/). Each folder below has a README that explains how to run and test it.

- [infra/](infra/): the AWS accounts, sign-ins, and Terraform for every environment, plus first-time setup and tear down.
- [.github/workflows/](.github/workflows/): the deploy, tear down, and model approval workflows for dev and prod.
- [data_pipeline/](data_pipeline/): turns uploaded rulebooks into searchable passages.
- [model/](model/): searches the passages and writes cited answers.
- [api/](api/): the API contract and the Lambda handlers behind API Gateway.
- [frontend/](frontend/): the web app.
- [evaluation/](evaluation/): measures answer quality, safety, speed, and cost.

Agents working in this repo follow [AGENTS.md](AGENTS.md).
