# Running it on AWS

Nothing here has been deployed. The template is checked with `cfn-lint`, and the storage code is tested against a
simulated S3.

It makes a private bucket, a small job that runs the same collector, a weekly schedule that starts **off**, an
optional failure e-mail, and a table so Athena can query the data with SQL.

## Cost

About **$0.12 a month** with the failure e-mail, and about 2 cents without it, at US East prices seen on December 30, 2026.

| Part | Assumption | A month |
|---|---|---|
| [S3 storage](https://builder.aws.com/content/3MsnWYkMSmEeop3AwJy5hOA2mPE/amazon-s-decoded-the-five-prices-behind-one-bucket) | Up to 0.5 GB with old copies, $0.023 a GB | $0.01 |
| S3 requests | About 100 writes and 200 reads | under $0.01 |
| [Lambda](https://aws.amazon.com/lambda/pricing/) | 4.3 runs of 2 minutes at 1 GB, before the free tier | under $0.01 |
| [Scheduler](https://aws.amazon.com/eventbridge/pricing) | Inside 14 million free starts | $0 |
| [Logs](https://aws.amazon.com/cloudwatch/pricing/) | Inside 5 GB free | $0 |
| [Alarm](https://aws.amazon.com/cloudwatch/pricing/) | One, if not covered by the 10 free ones | $0.10 |
| [Athena](https://aws.amazon.com/athena/pricing/) | 100 small queries, $5 a TB, 10 MB minimum each | under $0.01 |

The assumptions are guesses until it has run once. Set an AWS budget alert anyway.

## Deploy

Needs the AWS CLI, signed in, and a bucket to upload code to. This creates billable resources.

```
mkdir -p build/collector
cp -r sector_signals aws/handler.py build/collector/
aws cloudformation package --template-file aws/template.yaml --s3-bucket YOUR-CODE-BUCKET --output-template-file aws/packaged.yaml
aws cloudformation deploy --template-file aws/packaged.yaml --stack-name sector-signals --capabilities CAPABILITY_IAM
```

Then run it once by hand and read the result:

```
aws lambda invoke --function-name sector-signals-collect --cli-read-timeout 700 out.json && cat out.json
```

When that looks right, turn on the weekly run by adding `--parameter-overrides ScheduleState=ENABLED AlertEmail=you@example.com`
to the deploy command.

To move history already collected on your computer: `aws s3 sync data s3://BUCKET/store`.

To remove it: `aws cloudformation delete-stack --stack-name sector-signals`. The bucket is kept on purpose, so delete
it by hand if you want the data gone.
