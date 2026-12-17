# Monthly price estimate

Board Game Arbiter is a serverless application, so most of its cost grows with use. This estimate covers both the development and production environments in `us-east-1`. The development environment also has the separate evaluation API. Prices are in US dollars and were checked on December 15, 2026. They are estimates, not quotes; AWS can change its prices.

The most useful planning figure is about **$0.007 per rules question**, plus about **$8 per month** for monitoring resources that exist even when nobody uses the application. At the expected class-project usage of 1,000 user questions and 200 evaluation questions per month, the project should cost about **$17 per month** before taxes.

## Usage scenarios

The estimate uses three scenarios so that the result does not depend on one guess about traffic.

| Assumption | Class project | Moderate use | Higher use |
| --- | ---: | ---: | ---: |
| User questions per month | 1,000 | 10,000 | 100,000 |
| Evaluation questions per month | 200 | 1,000 | 5,000 |
| Rulebooks uploaded per month | 5 | 20 | 100 |
| Rulebooks retained | 20 | 100 | 500 |
| Average extracted tokens per rulebook | 100,000 | 100,000 | 100,000 |
| Average Claude input tokens per question | 5,250 | 5,250 | 5,250 |
| Average Claude output tokens per question | 300 | 300 | 300 |

The token assumptions include the question, system instructions, and the ten retrieved rulebook passages. A real bill should replace these assumptions with the token metrics already recorded by the application.

## Rates used

The deployed answer model is the US cross-region inference profile for Claude Haiku 4.5. Its standard price is $1.10 per million input tokens and $5.50 per million output tokens. Titan Text Embeddings V2 costs $0.02 per million input tokens. See [Amazon Bedrock pricing](https://aws.amazon.com/bedrock/pricing/) and [Anthropic's AWS Bedrock price list](https://assets.claude.com/9e03129acc36d31970777d336f969bb53dc84355.pdf#page=7).

The other rates used for the estimate are:

| Service | Rate used | Pricing source |
| --- | ---: | --- |
| Lambda requests | $0.20 per million requests | [AWS Lambda pricing](https://aws.amazon.com/lambda/pricing/) |
| Lambda Arm compute | $0.0000133334 per GB-second | [AWS Lambda pricing](https://aws.amazon.com/lambda/pricing/) |
| API Gateway HTTP API | $1.00 per million requests | [Amazon API Gateway pricing](https://aws.amazon.com/api-gateway/pricing/) |
| Step Functions Standard | $0.000025 per state transition | [AWS Step Functions pricing](https://aws.amazon.com/step-functions/pricing/) |
| S3 Vectors storage | $0.06 per GB-month | [Amazon S3 pricing](https://aws.amazon.com/s3/pricing/) |
| S3 Vectors writes | $0.20 per GB written | [Amazon S3 pricing](https://aws.amazon.com/s3/pricing/) |
| S3 Vectors query request | $2.50 per million queries, plus data processed | [Amazon S3 pricing](https://aws.amazon.com/s3/pricing/) |
| S3 Standard storage | $0.023 per GB-month for the first 50 TB | [Amazon S3 pricing](https://aws.amazon.com/s3/pricing/) |
| CloudWatch standard alarm | $0.10 per alarm-month | [Amazon CloudWatch pricing](https://aws.amazon.com/cloudwatch/pricing/) |
| CloudWatch log ingestion | $0.50 per GB | [Amazon CloudWatch pricing](https://aws.amazon.com/cloudwatch/pricing/) |
| Secrets Manager secret | $0.40 per secret-month | [AWS Secrets Manager pricing](https://aws.amazon.com/secrets-manager/pricing/) |
| Secrets Manager API calls | $0.05 per 10,000 calls | [AWS Secrets Manager pricing](https://aws.amazon.com/secrets-manager/pricing/) |
| Route 53 basic health check | $0.50 per health check-month | [Amazon Route 53 pricing](https://aws.amazon.com/route53/pricing/) |
| Route 53 HTTPS health-check option | $1.00 per health check-month | [Amazon Route 53 pricing](https://aws.amazon.com/route53/pricing/) |
| AppConfig configuration request | $0.0000002 per request | [AWS Systems Manager pricing](https://aws.amazon.com/systems-manager/pricing/) |
| AppConfig configuration received | $0.0008 per changed configuration delivered | [AWS Systems Manager pricing](https://aws.amazon.com/systems-manager/pricing/) |
| Amplify Hosting data transfer out | $0.15 per GB served | [AWS Amplify Hosting pricing](https://aws.amazon.com/amplify/amplifyhosting/) |

SQS includes one million requests per month, and Step Functions includes 4,000 state transitions per month. Those allowances do not expire. See [Amazon SQS pricing](https://aws.amazon.com/sqs/pricing/) and [AWS Step Functions pricing](https://aws.amazon.com/step-functions/pricing/). The totals below do not depend on introductory AWS credits.

## Per-question cost

One question invokes Titan once to embed the question, queries S3 Vectors, calls Claude once, and runs through API Gateway and a 256 MB Lambda. The estimate assumes a 2.5-second Lambda execution.

| Component | Calculation | Cost per question |
| --- | ---: | ---: |
| Claude input | 5,250 / 1,000,000 × $1.10 | $0.005775 |
| Claude output | 300 / 1,000,000 × $5.50 | $0.001650 |
| Titan question embedding | 100 / 1,000,000 × $0.02 | $0.000002 |
| Lambda compute and request | 0.25 GB × 2.5 seconds × $0.0000133334, plus request | $0.000009 |
| API Gateway request | $1.00 / 1,000,000 | $0.000001 |
| S3 Vectors query request and small-index processing | Rounded allowance | $0.000003 |
| AppConfig request | Two API calls × $0.0000002 | $0.0000004 |
| **Total** | | **$0.007440** |

This rounds to **$0.007 per question**, or about **$7.44 per 1,000 questions**. A cold Lambda may receive the current AppConfig document, but configuration delivery is cached by warm Lambda environments and contributes only a few cents at these traffic levels.

## Per-upload cost

One rulebook upload stores the original file, extracts and chunks it in a 1 GB Lambda, embeds the chunks in a 512 MB Lambda, writes vectors, and uses a Standard Step Functions workflow and an SQS FIFO message. The estimate assumes 30 processor seconds, 20 indexer seconds, 100,000 extracted tokens, about 225 chunks, a 10 MB PDF, and no retries.

| Component | Calculation | Cost per upload |
| --- | ---: | ---: |
| Titan document embeddings | 100,000 / 1,000,000 × $0.02 | $0.002000 |
| Processor Lambda | 1 GB × 30 seconds × $0.0000133334 | $0.000400 |
| Indexer Lambda | 0.5 GB × 20 seconds × $0.0000133334 | $0.000133 |
| Step Functions | Three transitions × $0.000025 | $0.000075 |
| SQS, S3 requests, and vector write | Rounded allowance | $0.000300 |
| **Total processing cost** | | **$0.002908** |

The processing cost rounds to **$0.003 per uploaded rulebook**. Retaining one 10 MB original plus extracted text, chunks, versions, and vectors is estimated at about **$0.001 per rulebook per month**. Storage is deliberately rounded up because PDF and extracted-text sizes vary.

## Fixed monthly cost

Terraform creates one HTTPS Route 53 health check and 13 CloudWatch alarm resources in each environment. The two HTTPS health checks cost $3.00 per month. Several CloudWatch alarms evaluate more than one metric, so the estimate allows $5.00 per month for alarms rather than counting only the 26 alarm resources. The two dashboards and the small number of custom metrics should fit within the CloudWatch free allowance at the estimated usage. Therefore, this estimate uses a conservative **$8.00 fixed monthly monitoring cost**.

The website is an Amplify Hosting app, which bills for the data it serves rather than a monthly fee. Each visit downloads about 236 KB, and the estimate assumes five questions per visit. IAM roles, the SageMaker Model Package Group, EventBridge rules, SNS topics without delivered notifications, S3 buckets without stored data, and the AppConfig application do not add a standing hourly charge. They are billed only when an associated priced operation occurs.

The optional monthly BGG sync uses one Secrets Manager secret in each enabled environment. Its storage adds $0.40 per month for each enabled environment, plus a small number of secret retrieval and Lambda requests. The scenario totals below include one BGG secret for dev; enabling the sync in prod adds another $0.40 per month. Changed metadata also incurs the normal per-document processing and vector storage costs shown above.

## Monthly totals

| Cost category | Class project | Moderate use | Higher use |
| --- | ---: | ---: | ---: |
| Questions, including evaluation | $8.93 | $81.84 | $781.24 |
| Rulebook processing | $0.01 | $0.06 | $0.29 |
| Retained document and vector storage | $0.02 | $0.10 | $0.50 |
| Monitoring baseline | $8.00 | $8.00 | $8.00 |
| BGG token secret (dev) | $0.40 | $0.40 | $0.40 |
| Logs, API metadata, and small request charges | $0.10 | $0.50 | $3.00 |
| Amplify Hosting data transfer | $0.01 | $0.07 | $0.71 |
| **Estimated monthly total** | **$17.47** | **$90.97** | **$794.14** |
| **Planning range** | **$14–$21** | **$73–$109** | **$635–$953** |

The planning range is 20% below and above the calculated total. It covers changes in answer length, Lambda duration, log volume, and document size; it does not cover a model change or an unusual traffic spike.

## Scaling to 10,000 daily users

The [architecture](architecture.md) describes how the system would change to serve 10,000 daily users. This estimate assumes those users ask 50,000 questions a day, or about 1.5 million a month, and that the library grows to 5,000 rulebooks with 500 new uploads a month. Evaluation stays at 5,000 questions a month.

The answer cache matters most at this size, because every repeated question it answers skips Bedrock and saves about $0.0074. Nobody knows yet how often players repeat a question, so the estimate assumes the cache answers 30% of them. Without the cache, the questions alone would cost about $11,200 a month. The cache and the per-visitor daily limits use DynamoDB on demand, at $0.625 per million writes, $0.125 per million reads, and $0.25 per GB-month ([Amazon DynamoDB pricing](https://aws.amazon.com/dynamodb/pricing/on-demand/)).

If each user visits the site once a day, it serves about 300,000 visits a month. At about 236 KB per visit, that is about 70 GB of data, which Amplify Hosting bills at $0.15 per GB ([AWS Amplify Hosting pricing](https://aws.amazon.com/amplify/amplifyhosting/)).

| Cost category | 10,000 daily users |
| --- | ---: |
| Questions, including evaluation, with 30% answered from the cache | $7,868 |
| Rulebook processing | $1.50 |
| Retained document and vector storage | $5 |
| Monitoring baseline | $8 |
| Logs, API metadata, and small request charges | $45 |
| BGG token secret (dev) | $0.40 |
| Amplify Hosting data transfer | $11 |
| DynamoDB cache and daily limits, plus the new alarms | $5 |
| **Estimated monthly total** | **$7,944** |
| **Planning range** | **$6,355–$9,533** |

The S3 Vectors part of the question cost assumes each search reads an index of about 1.1 million vectors of about 6 KB each. The logs line scales the higher-use allowance by the number of questions. Raising AWS quotas costs nothing.

## What changes the total most

Claude input and output tokens dominate the estimate. Every additional 1,000 input tokens per question adds $1.10 per 1,000 questions, and every additional 100 output tokens per question adds $0.55 per 1,000 questions at the cited Bedrock rates. Uploading and indexing rulebooks is inexpensive by comparison.

The estimate excludes taxes, paid AWS support, a custom domain, retries caused by failures, and internet data transfer other than the website's. It also assumes the two environments remain in `us-east-1`, the current models remain unchanged, and the application does not enable provisioned throughput or Lambda provisioned concurrency.

The CloudWatch dashboard already reports estimated Bedrock spend and average tokens per answer. After a representative test month, replace the token, duration, storage, and log assumptions in this document with Cost Explorer and CloudWatch measurements.
