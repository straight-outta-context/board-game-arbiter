## Indexing queue

The encrypted FIFO queue and its dead-letter queue add a small request-based cost. AWS bills SQS for API requests; each send, receive, or delete action counts, and each month includes 1 million free requests. A normal indexing job needs a send, receive, and delete request, with additional receives possible during retries. The queue and Lambda worker run in the same region, so the estimate excludes inter-region data transfer. See [Amazon SQS pricing](https://aws.amazon.com/sqs/pricing/) for the current rates and free-tier terms.
