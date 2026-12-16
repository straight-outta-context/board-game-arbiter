This folder sets up and tears down everything on AWS: the Organization with its dev and prod accounts, team sign-ins, the budget, GitHub's access to AWS, and the Terraform for each environment. The platform engineer owns it, except for each service's file in modules/app/, which belongs to the role that owns that service.

The optional BGG metadata sync is part of `modules/app/data_pipeline.tf`. It creates a monthly EventBridge rule, a Lambda, and an empty Secrets Manager secret named bga-dev-bgg-api-token or bga-prod-bgg-api-token in each environment. The sync does nothing until someone puts the approved BGG token in that secret (Decision 34). See [data ingestion](../data_pipeline/README.md#monthly-boardgamegeek-metadata-sync) for setup and operational details.

To see how an environment is doing, sign in through the access portal to its account, open CloudWatch, choose Dashboards, and open bga-dev or bga-prod. The dashboard has five sections, and the Runbook section below explains each alarm on it. Its totals cover whatever time range is picked at the top of the dashboard.

# First-Time Setup

1. Create an AWS account at https://aws.amazon.com and sign in as the root user. Creating an Organization in step 4 moves the account to the Paid plan, and any Free plan credits are lost. If you have credits you want to use, use them before step 4.
2. Turn on MFA for the root user. Open the account menu in the top right, choose Security credentials, and assign an MFA device.
3. Pick a region in the top right of the console. We use US East (N. Virginia), which is us-east-1. You can pick another region, but make sure Amazon Bedrock is available there, and use that same region in every step below and in Terraform.
4. Open AWS Organizations and choose Create an organization. Keep all features turned on.
5. Open IAM Identity Center and choose Enable. This sets up the sign-in page your team will use.
6. In IAM Identity Center, go to Settings, open the Authentication tab, choose Configure under Standard authentication, check Send email OTP, and save. Terraform creates your teammates' users later, and AWS does not send invite emails to users made that way. This setting emails them a code the first time they try to sign in so they can set a password.
7. In IAM Identity Center, add a user for yourself under Users. Accept the invite email, set a password, and set up MFA.
8. In IAM Identity Center, create a permission set named bga-admin from the AdministratorAccess managed policy. Then go to AWS accounts, select the management account, and assign your user with that permission set.
9. Copy the AWS access portal URL from the Settings summary section of the IAM Identity Center dashboard. You need it for the next steps, and your team will use it to sign in.
    - Optionally, give it an easier address first. Choose Customize under AWS access portal URL, enter a name such as your team name, and save. You can only do this once.
10. Install the AWS CLI by following https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html. If you use Homebrew on a Mac, you can run `brew install awscli` instead.
11. Install Terraform by following https://developer.hashicorp.com/terraform/install. If you use Homebrew on a Mac, you can run `brew install hashicorp/tap/terraform` instead.
12. Install the GitHub CLI by following https://cli.github.com and sign in with `gh auth login`. You need to be an admin on the GitHub repository. If you use Homebrew on a Mac, you can run `brew install gh` instead.
13. Run `aws configure sso` to connect the AWS CLI to your account, and answer its questions as follows.
    - SSO session name: `bga`. This is just a label for your sign-in.
    - SSO start URL: the access portal URL from step 9.
    - SSO region: the region where you turned on IAM Identity Center, such as `us-east-1`.
    - SSO registration scopes: `sso:account:access`.
    - A browser window then asks you to allow an app whose name starts with botocore-client. Choose Allow. If no browser opens, copy the link the CLI prints into one. On a machine without a browser, run `aws configure sso --use-device-code` instead, which gives you a link and a code to enter on any device.
    - Back in the terminal, pick the management account and bga-admin. If there is only one choice, the CLI picks it for you.
    - Default client Region: the same region, such as `us-east-1`.
    - CLI default output format: `json`.
    - Profile name: `bga-admin`.
14. Check that it worked with `aws sts get-caller-identity --profile bga-admin`. It should print your management account ID. When your sign-in expires later, run `aws sso login --profile bga-admin`.
15. Sign out of the root user. From here on, sign in through the access portal.
16. Make sure the GitHub repository has its first commit on main and a dev branch. If the repository is empty, push your code with `git push origin main`, then create dev from it with `git push origin main:dev`.
17. From the infra folder, run `./setup.sh` in bash, or `.\setup.ps1` in PowerShell. It asks a few questions, creates the S3 bucket that holds the Terraform state, runs the org and access folders, and then sets up the GitHub repository. Each folder shows what it will create and waits for you to type yes.
    - It asks for an email address for the dev account and one for the prod account. AWS needs a different email address for every account, but you do not need new inboxes. Gmail, Outlook, and many other email services ignore anything after a plus sign in the first part of an address, so mail sent to name+bga-dev@gmail.com arrives in the inbox for name@gmail.com. AWS still treats it as a separate address.
    - It asks for each teammate's username, email, name, role, and GitHub username in turn. Leave the username empty when you are done. The GitHub username is optional and only needed for the Approve model workflow.
    - Creating the dev and prod accounts can take a few minutes.
    - On GitHub, it makes dev the default branch, adds the dev and prod environments with the values the workflows need, and adds the branch rules for main and dev.
    - It also saves the budget alert email as the ALERT_EMAIL secret and the monthly budget as the MONTHLY_BUDGET_USD variable, so alarm emails go to the same address and the daily spend alarm follows the budget. It saves each teammate's email, grouped by role, as the ROLE_ALERT_EMAILS secret, so teammates get the alarms their role owns. It saves the GitHub usernames of the model engineers as the MODEL_ENGINEERS variable, so they can run the Approve model workflow. To let a teammate with another role approve model versions too, add approves_models = true to their entry in infra/org/terraform.tfvars. That adds them to MODEL_ENGINEERS and gives them bga-model-approver in prod. If you change any of these answers, such as adding a teammate, run ./setup.sh again.
    - It saves your answers in infra/org/terraform.tfvars and infra/access/terraform.tfvars, which git ignores. Later runs use those files instead of asking again. To change something, such as adding a teammate, edit the file and run ./setup.sh again. Anyone you remove from team_members loses their sign-in.
    - To change a role's permissions, edit infra/org/identity_center.tf and run ./setup.sh again.
    - setup.ps1 does the same thing as setup.sh, so wherever this README says setup.sh, PowerShell users can run setup.ps1. If PowerShell says running scripts is disabled, run `powershell -ExecutionPolicy Bypass -File .\setup.ps1` instead.
18. After the first deploy to each environment, AWS emails a subscription confirmation to the alert address and to each teammate. Everyone has to click the link in it, or their alarm emails will not arrive. Each rebuild after a tear down sends new ones.
19. Send your teammates the access portal URL. The first time they sign in, AWS emails them a code so they can set a password.

# Tear Down

1. To undo everything setup.sh and the workflows created, sign in with `aws sso login --profile bga-admin` and run `./full-teardown.sh` in bash, or `.\full-teardown.ps1` in PowerShell, from the infra folder. Type your management account ID when it asks. It removes the GitHub repository settings that setup.sh added, destroys everything in prod and dev, removes the GitHub deploy roles, deletes your teammates' sign-ins and the budget, closes the dev and prod accounts, deletes the state bucket, and deletes the answers setup.sh saved. Only what you made by hand in First-Time Setup is left, and none of it costs money.
    - If it finds resources in dev or prod that Terraform did not make, it stops and lists them. Closing an account does not always stop their charges, so delete them by hand and run it again.
    - Closed accounts stay in your Organization as suspended for 90 days, and you can reopen one in that time by signing in as its root user. After that, AWS removes them for good.
    - The leftover check only finds resources with tags, so look at Billing in the console a day later to make sure nothing is still costing money.
    - full-teardown.ps1 does the same thing as full-teardown.sh. If PowerShell says running scripts is disabled, run `powershell -ExecutionPolicy Bypass -File .\full-teardown.ps1` instead.
2. To rebuild after a full tear down, run `./setup.sh` again. Give it new email addresses for the dev and prod accounts, such as name+bga-dev2@gmail.com, because a closed account's email can never be used again. The new accounts get new IDs, so update them in GitHub before running the deploy workflows.

# Runbook

Every alarm emails the platform engineer when it fires and again when it clears. Teammates with the model-eng role also get the no-ruling, evaluation, and canary alarms, and teammates with the data-eng role also get the failed-upload alarm. To look into one, sign in through the access portal to the account that sent it, open CloudWatch, choose Dashboards, and open bga-dev or bga-prod. The dashboard's five sections match the steps below. In prod you can look but not change anything by hand, apart from approving model versions, so every fix goes through a pull request.

1. bga-ENV-lambda-errors: a Lambda function failed or timed out.
    - In section 1 of the dashboard, find which function had errors, then open its log group in CloudWatch Logs and read the error.
    - If it is the processor or indexer, follow step 2 as well. If it is the chat function, follow step 4 as well.
    - If it started right after a deploy, roll back the code as in the last step.
2. bga-ENV-upload-failed: a rulebook upload did not become searchable.
    - Open Step Functions, choose bga-ENV-ingestion, and open the failed run. The error and its cause are shown on the failed step.
    - If the failure is on indexing, check the bga-ENV-ingestion-indexing-dlq.fifo queue in Amazon SQS for jobs that repeatedly failed delivery.
    - Common causes are a game that is not in model/arbiter/games.json and a PDF that needs a password. Tell whoever uploaded it, and upload it again once the cause is fixed.
3. bga-ENV-no-ruling-rate: most recent answers found no ruling.
    - In section 3, check whether the retrieved passages suddenly got farther away. If so, ask the model engineer to check that the vector index still has chunks for that game.
    - If it started right after a deploy, roll back the code as in the last step.
4. bga-ENV-api-5xx: the API returned server errors.
    - In section 4, see which requests failed, then read the chat function's log for lines that start with "Unhandled error".
    - Check section 1 for Bedrock errors or throttling. The ingestion indexer retries temporary Bedrock failures, and a FIFO queue processes indexing jobs one at a time without reserving Lambda concurrency. Chat and evaluation calls can still be throttled; avoid running evaluation bursts, and ask AWS for a higher Bedrock quota in Service Quotas if throttling continues.
    - If it started right after a deploy, roll back the code as in the last step.
5. bga-ENV-chat-latency: chat answers are slow.
    - In section 4, the answer time split shows whether search or the model is slow. Section 1 shows Bedrock's own latency.
    - Slow model answers usually come from AWS and pass. If search is slow, or it lasts more than a day, tell the model engineer.
6. bga-ENV-api-health-check: the game list stopped loading from outside AWS.
    - Open the website and try the game list. Then check the latest Deploy run in GitHub Actions, since a failed or half-finished deploy is the usual cause.
    - If the environment was just torn down, this alarm is expected and goes away when the next deploy rebuilds it.
7. bga-ENV-daily-bedrock-spend: one day's estimated Bedrock spend passed a thirtieth of the monthly budget.
    - In section 5, check tokens per answer and questions per day. Evaluation runs count too, so check whether a deploy ran the evaluation several times that day.
    - If spending keeps climbing and the cause cannot be fixed quickly, run the Tear down workflow for that environment. Everything comes back with the next deploy.
8. bga-ENV-candidate-error-rate, -errors, -latency, -dependency-errors, or -configuration-errors: a newly approved model version failed during its two-hour canary.
    - Nothing needs doing to protect users. The canary rolls the candidate back as soon as one of these fires, and the email is the record that it happened.
    - Tell the model engineer which alarm fired. The canary widget in section 3 and the chat function's log show what went wrong. The candidate stays approved in the registry, so it needs fixing and registering again rather than approving again.
9. bga-ENV-evaluation-pass-rate: a model candidate scored below the pass mark, so the deploy rejected it.
    - The live app is not affected, because a rejected candidate never serves traffic. The deploy run in GitHub Actions also shows the failure.
    - Tell the model engineer. The full report is uploaded to the data bucket under evaluations/, the rejected registry version records where, and the evaluation widget in section 3 shows the score next to the pass mark.
10. Rolling back code: revert the pull request that caused the problem. On GitHub, open the merged pull request and choose Revert, which opens a new pull request. Merging it into dev deploys the fix to dev, and a pull request from dev into main takes it to prod. Prompt and answer settings live in the code, so they roll back the same way.

# Decision Log

1. Everything runs in us-east-1, since the Bedrock models and knowledge bases we need are available there.
2. AWS is set up as an Organization with three accounts: a management account, a dev account, and a prod account. Nothing done in dev can touch prod.
3. The dev and prod accounts use plus addresses of the management account's email, such as name+bga-dev@gmail.com, so no new inboxes are needed.
4. Each team member signs in through IAM Identity Center with the role for their part of the project: bga-admin for the platform engineer, or bga-model-eng, bga-data-eng, or bga-frontend-eng. Each role only gets what that work needs.
5. By convention, nobody changes prod by hand, including the platform engineer, whose sign-in has admin access in dev. Prod's infrastructure and code only change through GitHub Actions. The one exception is approving a model version, which decides what users see and so stays a person's choice after the deploy has evaluated it. In prod, everyone signs in with bga-readonly. The platform engineer, the model engineers, and anyone with approves_models = true in infra/org/terraform.tfvars also get bga-model-approver, which is read-only except that it can approve or reject a model version and read which version is serving. The Approve model workflow, in Decision 32, approves a version without a sign-in. The management account can still reach prod, which full-teardown.sh relies on.
6. GitHub Actions signs in to AWS with OIDC, so no access keys are stored in GitHub.
7. Terraform keeps its record of what it built in an S3 bucket in the management account. setup.sh creates the bucket and only full-teardown.sh deletes it. No workflow touches it, because every workflow needs that record to work.
8. The monthly budget is $100, and budget alerts go to the platform engineer.
9. The repo has two long-lived branches: dev (the default) and main (prod).
10. Pull requests into main need one approval from any team member and can only be merged with a merge commit. Squashing would make main's history differ from dev's and cause conflicts on every later pull request. Pull requests into dev need no review.
11. Every deployment runs the tests, builds the data pipeline's Lambda package, runs Terraform, and then deploys the website. It publishes and evaluates a model candidate only when model code, model requirements, or evaluation inputs changed; a manual deployment always does so. The tests run before the workflow signs in to AWS, so a failing test stops the deployment before anything changes. The build has to come before Terraform because the package includes Python libraries that Terraform cannot install, and Terraform uploads the package to Lambda itself. Terraform only changes what is different from its record, so running it every time is safe and keeps the infrastructure in sync with the repo.
12. Every push to dev deploys to the dev environment.
13. Merging a pull request from dev into main deploys to prod. The platform engineer can also run this workflow by hand, for example to rebuild prod after a tear down.
14. Each environment has a tear down workflow that removes everything in it, including storage. Only the platform engineer can tear down prod. The prod tear down workflow checks who started it and stops unless it is the platform engineer.
15. Terraform is split into folders that run in order, each with its own state file. infra/org/ creates the accounts, sign-ins, and budget. infra/access/ lets GitHub Actions into the dev and prod accounts. infra/environments/dev/ and infra/environments/prod/ hold everything in each environment and are the only folders the workflows run. infra/modules/ holds shared building blocks, so dev and prod are built from the same code. A tear down only destroys an environment folder, so accounts, sign-ins, and the GitHub connection survive it.
16. setup.sh saves its answers in terraform.tfvars files in the org and access folders. Git ignores these files, so nothing personal is stored in the repo. To change an answer, such as adding a teammate, edit the file and run setup.sh again.
17. GitHub Actions uses a deploy role in the dev account and another in the prod account. Each has full admin access, but only inside its own account, and only workflows from this repo deploying to that environment can use it. Terraform has to create whatever services the team adds, so a narrower list of permissions would break deploys.
18. A full tear down script, full-teardown.sh, undoes everything setup.sh and the workflows created, including closing the dev and prod accounts and deleting the state bucket. The platform engineer runs it from their own computer with the management account. Closed accounts' email addresses cannot be reused, so each rebuild uses new plus addresses.
19. Team members may experiment in the dev console, but anything that needs to last goes into Terraform. Dev can be torn down at any time.
20. Deploys and tear downs for the same environment wait in line instead of running at the same time, so two pushes close together do not collide.
21. Repository settings, such as branch rules, environments, and variables, are set with gh commands in setup.sh instead of Terraform, so no tear down can ever delete a branch or the repository.
22. Everything in the app lives in one shared module, infra/modules/app/, which both the dev and prod folders build, so dev and prod always match. Each service gets its own file in that folder. A service that is built more than once gets its own subfolder instead, like the API in api/, which is built once for the app and again in dev as the evaluation API.
23. Every Terraform variable a team member adds needs a default value, and every S3 bucket needs force_destroy = true. Tear downs only pass in the region and account, and a bucket with files in it cannot be deleted otherwise.
24. The website is hosted on AWS Amplify, with one Amplify app in each environment. Amplify is not connected to GitHub. The deploy workflow builds the site and uploads it after Terraform runs, so no GitHub token is stored in AWS and the site never goes out before the API it calls.
25. The website uses Amplify's free amplifyapp.com address instead of a custom domain. It costs nothing, but the address changes when an environment is torn down and rebuilt.
26. Browsers may only call the API from the environment's own Amplify site. Dev also allows localhost, so the frontend can run locally against dev. This only limits browsers, so scripts such as the evaluation runner still work.
27. The dev website has no password. A password on the site would not protect the API, and it would add a secret to manage.
28. setup.sh and full-teardown.sh each have a PowerShell version, setup.ps1 and full-teardown.ps1, so the platform engineer can set up or tear down from macOS, Linux, or Windows without extra tools. Each pair must do the same thing, so a change to one script goes into the other in the same commit.
29. The tests live in one workflow, tests.yml. Pull requests into dev and main run it, so a failing test shows up before a merge, and the deploy workflow runs it as its first job. Keeping the test list in one file means the two can never disagree about what gets tested.
30. Each environment has a CloudWatch dashboard and alarms, defined in infra/modules/app/monitoring.tf. The dashboard has five sections, infrastructure, pipeline, model, application, and business, and every alarm has a widget in its section. That includes the five canary alarms, which roll a failing model candidate back, and an alarm on each candidate's evaluation pass rate. Alarms email the budget alert address through one SNS topic per environment, and the alarms a role owns also go to that role's topic, which emails its teammates. Both happen in dev and prod, so everyone sees them working even while prod gets little traffic. The emails reach Terraform as GitHub secrets because the repo and its deploy logs are public.
31. Operational steps for alarms and rollbacks live in the Runbook section of this README rather than a separate file, to keep the number of docs small.
32. The Approve model workflow, approve-model.yml, approves a model version in dev or prod. Only the platform engineer and the GitHub users in the MODEL_ENGINEERS variable can start it, from main for prod. setup.sh sets that variable from infra/org/terraform.tfvars, the same as every other repository setting (Decision 21). Run with no version, it only lists the waiting versions with their evaluation results, the stable version, and any version in its canary, so nobody has to guess a version number. Run with a version, it uses the environment's deploy role and approves only a version that is waiting for approval while no other version is in its canary. Each deploy's summary links to it. It needs no reviewer, because the deploy has already evaluated the version and the canary rolls back a bad one.
33. Rule documents upload from the browser directly to the existing data bucket's `raw/` prefix with a five-minute presigned S3 URL. The API creates the URL and starts the unchanged ingestion workflow after it verifies the object exists. Keeping file bytes out of the API Gateway-to-Lambda request avoids their payload limits without adding another bucket.
34. Terraform creates the BGG token secret in each environment without a value, and a person puts the token in it by hand. Terraform then knows the secret's ARN, so nobody copies it into GitHub, teardown deletes the secret with the rest of the environment, and the token never reaches Terraform state or GitHub.
