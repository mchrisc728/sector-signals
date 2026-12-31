# Running it on AWS

`dist/sector-signals.yaml` is the whole setup in one file, with the job's code inside it. `python aws/build.py` makes it
from `aws/template.yaml` and the package.

It makes a private bucket, a job that runs the same collector, a weekly start (Mondays), and, if you ask for them, a
failure e-mail and a table for SQL queries. The sector returns may not be passed on, so the bucket stays private.

## Cost

About **2 to 7 cents a month**, or up to 17 cents with the optional failure e-mail, at US East prices seen on December 30, 2026.

| Part | Assumption | A month |
|---|---|---|
| [S3 storage](https://builder.aws.com/content/3MsnWYkMSmEeop3AwJy5hOA2mPE/amazon-s-decoded-the-five-prices-behind-one-bucket) | Up to 0.5 GB with old copies, $0.023 a GB | $0.01 |
| S3 requests | About 100 writes and 200 reads | under $0.01 |
| [Lambda](https://aws.amazon.com/lambda/pricing/) | 4.3 runs of 2 to 13 minutes at 1 GB, before the free tier | $0.01 to $0.05 |
| [Weekly start](https://aws.amazon.com/eventbridge/pricing) | About 4 | under $0.01 |
| [Logs](https://aws.amazon.com/cloudwatch/pricing/) | Inside 5 GB free | $0 |
| [Alarm](https://aws.amazon.com/cloudwatch/pricing/) | One, if not covered by the 10 free ones | $0.10 |
| [Athena](https://aws.amazon.com/athena/pricing/), only if you turn it on | 100 small queries, $5 a TB, 10 MB minimum each | under $0.01 |

The first complete run, on December 30, 2026, took 7.5 minutes and used 271 MB of memory. The other assumptions are estimates.

## Set it up

1. In the AWS console, open **CloudFormation** in the region you use and choose **Create stack**, **With new resources**.
2. Choose **Upload a template file** and pick `dist/sector-signals.yaml`.
3. Name the stack `sector-signals` and leave the four settings as they are.
4. Tick the box about IAM resources and press **Submit**.

## First run

1. When the stack says `CREATE_COMPLETE`, open its **Outputs** tab and the **FirstRun** link.
2. Press **Test**. Any test event will do. It takes one to thirteen minutes, because
   Wikipedia and the news archive have to be asked slowly.
3. The answer lists all 16 sources, each with "OK, through 2026-10" or "FAILED" and the reason. Good sources are saved even
   when another fails, and pressing Test again is safe.

If `eia_oil` says 403 or `wikipedia_ai_views` says 429, those sites want to know who is asking. Update the stack and fill in
**Contact** with an email or web address of your choice. It goes to those two sites and nowhere else. Pressing Test again asks
only for what is missing from Wikipedia and the news archive.

A run started by hand shows as succeeded even if a source failed, so read the list. A weekly run with a failed source
ends as an error.

## Getting the data back

Every run writes one file, `sector-signals-data.zip`. Open the **DataFile** link in Outputs, tick the file and press
**Download**. Then:

```
python -m sector_signals load sector-signals-data.zip --store data
python -m sector_signals analyze --store data
python -m sector_signals recent --store data
python -m sector_signals ai --store data
```

No access key is needed anywhere.

## Take it down

Delete the stack. The bucket is kept on purpose, so empty and delete it by hand if you want the data gone.
