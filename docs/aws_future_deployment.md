# AWS Deployment Guide: NSME Student Hiring Chatbot

End-to-end runbook for moving the local Streamlit prototype onto AWS using the target
architecture: **S3 → Textract → Lambda → Bedrock Knowledge Base + OpenSearch Serverless → API Gateway**.

Work through the phases in order. Each phase is independently testable so you can
stop after any phase and still have a working piece.

---

## Local → AWS component map

| Prototype | AWS service |
| --- | --- |
| `data/raw/` | S3 raw bucket |
| `ingest.py` PDF/DOCX/XLSX parsing | Textract + Lambda (ingestion) |
| `data/processed/chunks.json` | S3 processed bucket (JSONL) |
| TF-IDF vectorstore | OpenSearch Serverless, managed by Bedrock KB |
| `rag.py` retrieval + answer | Bedrock `RetrieveAndGenerate` |
| `app.py` chat page | API Gateway + query Lambda + Streamlit (or static frontend) |
| `human_review_queue.json` | DynamoDB |
| `routing_rules.json` | Environment config or DynamoDB item |

## Costs to expect (rough, us-west-2)

- **OpenSearch Serverless: ~$175/month minimum** for one collection (2 OCU indexing + 2 OCU search at ~$0.24 per OCU-hour). This is the main fixed cost. Delete the collection when you are not demoing.
- Bedrock Titan Text Embeddings v2: pennies for this corpus.
- Bedrock Claude Haiku for generation: fractions of a cent per query.
- Textract async detection: $1.50 per 1,000 pages, one-time on ingest.
- Lambda + API Gateway + S3 + DynamoDB: pennies for demo traffic.

Set a **billing alarm at $10/month** before you start Phase 4.

---

## Phase 0 — Prerequisites

### 0.1 Region choice

Use **us-west-2 (Oregon)**. It supports Bedrock, Titan Embeddings v2, Bedrock
Knowledge Bases with OpenSearch Serverless, and Textract in the same region.
Everything below assumes `us-west-2`.

### 0.2 AWS CLI

```bash
aws --version              # v2 required
aws configure              # access key, secret, region us-west-2, output json
aws sts get-caller-identity
```

Record two variables you will reuse:

```bash
export AWS_REGION=us-west-2
export SUFFIX=nsme-hiring-<yourinitials>   # e.g. nsme-hiring-ap
export ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
```

### 0.3 Enable Bedrock model access (console)

1. Console → **Bedrock** → left nav **Model access** → **Manage model access**.
2. Request access to at least:
   - **Anthropic Claude 3.5 Haiku** (or any current Haiku model — cheapest for demo).
   - **Anthropic Claude 3.5 Sonnet** (better quality, optional).
   - **Amazon Titan Text Embeddings v2**.
3. Approvals are usually instant. Do not start Phase 4 until status is **Access granted**.

### 0.4 Budget alarm

Console → **Billing** → **Budgets** → **Create budget** → monthly cost budget
$10 → email alert at 80%. Confirm the email.

---

## Phase 1 — S3 buckets (raw + processed)

Two buckets: raw uploads land in one, extracted text lands in another. S3
bucket names are globally unique — the `$SUFFIX` above handles that.

### 1.1 Create the buckets

```bash
aws s3api create-bucket \
  --bucket raw-$SUFFIX \
  --region $AWS_REGION \
  --create-bucket-configuration LocationConstraint=$AWS_REGION

aws s3api create-bucket \
  --bucket processed-$SUFFIX \
  --region $AWS_REGION \
  --create-bucket-configuration LocationConstraint=$AWS_REGION
```

### 1.2 Harden both buckets

```bash
for B in raw-$SUFFIX processed-$SUFFIX; do
  aws s3api put-public-access-block \
    --bucket $B \
    --public-access-block-configuration \
    BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true

  aws s3api put-bucket-versioning \
    --bucket $B --versioning-configuration Status=Enabled

  aws s3api put-bucket-encryption \
    --bucket $B \
    --server-side-encryption-configuration '{
      "Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]
    }'
done
```

### 1.3 Layout convention

- `s3://raw-<SUFFIX>/inbox/*.pdf|docx|xlsx` — new admin uploads land here.
- `s3://processed-<SUFFIX>/text/<doc>/page-<n>.txt` — per-page Textract output (debug).
- `s3://processed-<SUFFIX>/chunks/<doc>.jsonl` — chunked text with metadata for the KB.

### 1.4 Upload the existing corpus

```bash
aws s3 cp data/raw/ s3://raw-$SUFFIX/inbox/ --recursive
aws s3 ls s3://raw-$SUFFIX/inbox/
```

You should see all six source documents. Nothing else happens yet — Phase 3
wires up the trigger that reacts to these objects.

---

## Phase 2 — IAM roles

Four roles: three Lambda execution roles + one Textract publish role. Create
them all up front so the Lambda code has a role to attach to.

### 2.1 Trust policies

`lambda-trust.json`:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": { "Service": "lambda.amazonaws.com" },
    "Action": "sts:AssumeRole"
  }]
}
```

`textract-trust.json`:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": { "Service": "textract.amazonaws.com" },
    "Action": "sts:AssumeRole"
  }]
}
```

### 2.2 Create the roles

```bash
aws iam create-role --role-name nsme-lambda-ingest-role \
  --assume-role-policy-document file://lambda-trust.json

aws iam create-role --role-name nsme-lambda-collect-role \
  --assume-role-policy-document file://lambda-trust.json

aws iam create-role --role-name nsme-lambda-query-role \
  --assume-role-policy-document file://lambda-trust.json

aws iam create-role --role-name nsme-textract-sns-role \
  --assume-role-policy-document file://textract-trust.json
```

### 2.3 Baseline Lambda logging

```bash
for R in nsme-lambda-ingest-role nsme-lambda-collect-role nsme-lambda-query-role; do
  aws iam attach-role-policy --role-name $R \
    --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
done
```

### 2.4 Ingest Lambda policy — `ingest-policy.json`

Replace `<SUFFIX>` and `<ACCOUNT_ID>` first.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["s3:GetObject"],
      "Resource": "arn:aws:s3:::raw-<SUFFIX>/*"
    },
    {
      "Effect": "Allow",
      "Action": ["textract:StartDocumentTextDetection"],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": ["iam:PassRole"],
      "Resource": "arn:aws:iam::<ACCOUNT_ID>:role/nsme-textract-sns-role"
    }
  ]
}
```

### 2.5 Collect Lambda policy — `collect-policy.json`

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["textract:GetDocumentTextDetection"],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": ["s3:PutObject", "s3:GetObject"],
      "Resource": "arn:aws:s3:::processed-<SUFFIX>/*"
    },
    {
      "Effect": "Allow",
      "Action": ["s3:GetObject"],
      "Resource": "arn:aws:s3:::raw-<SUFFIX>/*"
    }
  ]
}
```

### 2.6 Textract publish policy — `textract-sns-policy.json`

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": ["sns:Publish"],
    "Resource": "arn:aws:sns:us-west-2:<ACCOUNT_ID>:nsme-textract-complete"
  }]
}
```

### 2.7 Attach the inline policies

```bash
aws iam put-role-policy --role-name nsme-lambda-ingest-role \
  --policy-name ingest --policy-document file://ingest-policy.json

aws iam put-role-policy --role-name nsme-lambda-collect-role \
  --policy-name collect --policy-document file://collect-policy.json

aws iam put-role-policy --role-name nsme-textract-sns-role \
  --policy-name textract-sns --policy-document file://textract-sns-policy.json

aws iam attach-role-policy --role-name nsme-lambda-collect-role \
  --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaSQSQueueExecutionRole
```

Query Lambda permissions (Bedrock) are added in Phase 5 once the KB ID exists.

---

## Phase 3 — Textract ingestion pipeline

Async Textract flow:

1. `s3:ObjectCreated` on `raw-<SUFFIX>/inbox/` triggers **Lambda A** (`nsme-start-textract`).
2. Lambda A calls `StartDocumentTextDetection`.
3. Textract publishes completion to an **SNS topic**.
4. SNS fans out to an **SQS queue**.
5. **Lambda B** (`nsme-collect-textract`) pulls from SQS, fetches results, and writes JSONL chunks to `processed-<SUFFIX>`.

### 3.1 SNS + SQS

```bash
aws sns create-topic --name nsme-textract-complete
aws sqs create-queue --queue-name nsme-textract-jobs \
  --attributes VisibilityTimeout=300

TOPIC_ARN=$(aws sns list-topics \
  --query "Topics[?ends_with(TopicArn,'nsme-textract-complete')].TopicArn" \
  --output text)
QUEUE_URL=$(aws sqs get-queue-url --queue-name nsme-textract-jobs \
  --query QueueUrl --output text)
QUEUE_ARN=$(aws sqs get-queue-attributes --queue-url $QUEUE_URL \
  --attribute-names QueueArn --query 'Attributes.QueueArn' --output text)

aws sns subscribe --topic-arn $TOPIC_ARN \
  --protocol sqs --notification-endpoint $QUEUE_ARN
```

Allow the SNS topic to write to the SQS queue. Save as `sqs-policy.json`
(fill in the two ARNs):

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {"Service": "sns.amazonaws.com"},
    "Action": "sqs:SendMessage",
    "Resource": "<QUEUE_ARN>",
    "Condition": {"ArnEquals": {"aws:SourceArn": "<TOPIC_ARN>"}}
  }]
}
```

```bash
aws sqs set-queue-attributes --queue-url $QUEUE_URL \
  --attributes Policy="$(cat sqs-policy.json | tr -d '\n')"
```

### 3.2 Lambda A — `nsme-start-textract`

Create a local folder `lambda_start_textract/` with `handler.py`:

```python
import os
import urllib.parse
import boto3

textract = boto3.client("textract")

SNS_TOPIC_ARN = os.environ["SNS_TOPIC_ARN"]
TEXTRACT_ROLE_ARN = os.environ["TEXTRACT_ROLE_ARN"]

SUPPORTED = (".pdf",)  # Textract async supports PDF/TIFF

def lambda_handler(event, context):
    for record in event["Records"]:
        bucket = record["s3"]["bucket"]["name"]
        key = urllib.parse.unquote_plus(record["s3"]["object"]["key"])

        if not key.lower().endswith(SUPPORTED):
            print(f"Skipping non-PDF object: {key}")
            continue

        response = textract.start_document_text_detection(
            DocumentLocation={"S3Object": {"Bucket": bucket, "Name": key}},
            NotificationChannel={
                "SNSTopicArn": SNS_TOPIC_ARN,
                "RoleArn": TEXTRACT_ROLE_ARN,
            },
            JobTag=key.replace("/", "_")[:64],
        )
        print(f"Started Textract job {response['JobId']} for s3://{bucket}/{key}")

    return {"status": "ok"}
```

Package and deploy:

```bash
cd lambda_start_textract
zip -r ../start.zip .
cd ..

aws lambda create-function \
  --function-name nsme-start-textract \
  --runtime python3.12 \
  --handler handler.lambda_handler \
  --role arn:aws:iam::$ACCOUNT_ID:role/nsme-lambda-ingest-role \
  --zip-file fileb://start.zip \
  --timeout 60 \
  --environment "Variables={SNS_TOPIC_ARN=$TOPIC_ARN,TEXTRACT_ROLE_ARN=arn:aws:iam::$ACCOUNT_ID:role/nsme-textract-sns-role}"
```

Wire the S3 trigger:

```bash
aws lambda add-permission \
  --function-name nsme-start-textract \
  --statement-id s3invoke \
  --action lambda:InvokeFunction \
  --principal s3.amazonaws.com \
  --source-arn arn:aws:s3:::raw-$SUFFIX

aws s3api put-bucket-notification-configuration \
  --bucket raw-$SUFFIX \
  --notification-configuration "{
    \"LambdaFunctionConfigurations\": [{
      \"LambdaFunctionArn\": \"arn:aws:lambda:$AWS_REGION:$ACCOUNT_ID:function:nsme-start-textract\",
      \"Events\": [\"s3:ObjectCreated:*\"],
      \"Filter\": {\"Key\": {\"FilterRules\": [
        {\"Name\": \"prefix\", \"Value\": \"inbox/\"},
        {\"Name\": \"suffix\", \"Value\": \".pdf\"}
      ]}}
    }]
  }"
```

### 3.3 Lambda B — `nsme-collect-textract`

Create `lambda_collect_textract/handler.py`:

```python
import json
import os
import boto3

textract = boto3.client("textract")
s3 = boto3.client("s3")

PROCESSED_BUCKET = os.environ["PROCESSED_BUCKET"]
CHUNK_SIZE = 900
CHUNK_OVERLAP = 150


def split_text(text, size=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    text = " ".join(text.split())
    chunks, start = [], 0
    while start < len(text):
        piece = text[start:start + size].strip()
        if piece:
            chunks.append(piece)
        start += size - overlap
    return chunks


def get_all_blocks(job_id):
    blocks, token = [], None
    while True:
        kwargs = {"JobId": job_id, "MaxResults": 1000}
        if token:
            kwargs["NextToken"] = token
        resp = textract.get_document_text_detection(**kwargs)
        blocks.extend(resp.get("Blocks", []))
        token = resp.get("NextToken")
        if not token:
            break
    return blocks


def lambda_handler(event, context):
    for record in event["Records"]:
        # SQS body wraps an SNS envelope; the Textract payload is under Message.
        body = json.loads(record["body"])
        message = json.loads(body["Message"])

        if message.get("Status") != "SUCCEEDED":
            print(f"Textract job did not succeed: {message}")
            continue

        job_id = message["JobId"]
        loc = message["DocumentLocation"]
        key = loc["S3ObjectName"]

        blocks = get_all_blocks(job_id)
        pages = {}
        for b in blocks:
            if b["BlockType"] == "LINE":
                pages.setdefault(b.get("Page", 1), []).append(b["Text"])

        doc_name = key.rsplit("/", 1)[-1]
        doc_stem = doc_name.rsplit(".", 1)[0].replace(" ", "_")
        chunks = []

        for page_no, lines in sorted(pages.items()):
            page_text = "\n".join(lines)
            s3.put_object(
                Bucket=PROCESSED_BUCKET,
                Key=f"text/{doc_stem}/page-{page_no}.txt",
                Body=page_text.encode("utf-8"),
                ContentType="text/plain; charset=utf-8",
            )
            for i, piece in enumerate(split_text(page_text)):
                chunks.append({
                    "chunk_id": f"{doc_stem}_p{page_no}_c{i}",
                    "document_name": doc_name,
                    "page_number": page_no,
                    "section": "PDF page",
                    "source_type": "approved_document",
                    "text": piece,
                })

        jsonl_key = f"chunks/{doc_stem}.jsonl"
        body_bytes = ("\n".join(json.dumps(c) for c in chunks)).encode("utf-8")

        s3.put_object(
            Bucket=PROCESSED_BUCKET,
            Key=jsonl_key,
            Body=body_bytes,
            ContentType="application/x-ndjson",
        )
        s3.put_object(
            Bucket=PROCESSED_BUCKET,
            Key=f"{jsonl_key}.metadata.json",
            Body=json.dumps({
                "metadataAttributes": {
                    "document_name": doc_name,
                    "source_type": "approved_document",
                }
            }).encode("utf-8"),
            ContentType="application/json",
        )
        print(f"Wrote {len(chunks)} chunks for {doc_name}")

    return {"status": "ok"}
```

Deploy and wire SQS:

```bash
cd lambda_collect_textract
zip -r ../collect.zip .
cd ..

aws lambda create-function \
  --function-name nsme-collect-textract \
  --runtime python3.12 \
  --handler handler.lambda_handler \
  --role arn:aws:iam::$ACCOUNT_ID:role/nsme-lambda-collect-role \
  --zip-file fileb://collect.zip \
  --timeout 300 --memory-size 1024 \
  --environment "Variables={PROCESSED_BUCKET=processed-$SUFFIX}"

aws lambda create-event-source-mapping \
  --function-name nsme-collect-textract \
  --event-source-arn $QUEUE_ARN \
  --batch-size 1
```

### 3.4 Test the ingestion pipeline

```bash
aws s3 cp "data/raw/Appendix A - Form 105.pdf" "s3://raw-$SUFFIX/inbox/Form-105.pdf"
```

Watch both Lambdas' CloudWatch Log groups (`/aws/lambda/nsme-start-textract`
and `/aws/lambda/nsme-collect-textract`), then verify:

```bash
aws s3 ls s3://processed-$SUFFIX/text/Form-105/
aws s3 ls s3://processed-$SUFFIX/chunks/
aws s3 cp s3://processed-$SUFFIX/chunks/Form-105.jsonl - | head
```

You should see line-delimited JSON with `chunk_id`, `text`, `page_number`, etc.

**DOCX / XLSX note.** Textract only accepts image/PDF. For the DOCX policy
doc and the XLSX grant spreadsheet, either (a) convert to PDF once (LibreOffice
`--headless --convert-to pdf`) and upload the PDFs, or (b) extend Lambda A
with a branch that parses `.docx` with `python-docx` and `.xlsx` with
`openpyxl` (the same logic your local `ingest.py` uses) and writes chunks
directly to the processed bucket, skipping Textract. Simplest for the demo:
convert once.

---

## Phase 4 — Bedrock Knowledge Base + OpenSearch Serverless

Use the **Bedrock console wizard** — it will provision the OpenSearch
Serverless collection, index, service role, and KB in one flow. Doing it via
CLI is possible but a lot of moving parts.

### 4.1 Create the KB

1. Console → **Bedrock** → **Knowledge bases** → **Create knowledge base**.
2. Name: `nsme-hiring-kb`. Let AWS **create a new service role**.
3. Data source: **Amazon S3**.
   - S3 URI: `s3://processed-<SUFFIX>/chunks/`
   - Chunking strategy: **No chunking** (the JSONL is already chunked).
   - Parsing strategy: **Default parser**.
4. Embeddings model: **Amazon Titan Text Embeddings v2** (1024 dims).
5. Vector database: **Quick create a new vector store → Amazon OpenSearch Serverless**.
6. Review and **Create**. Provisioning takes 5–10 minutes for the collection.

### 4.2 Sync the data source

Once the KB shows **Available**:

1. Open the KB → **Data source** → **Sync**.
2. Wait for **Ready**. If a file fails, the sync UI shows the row-level error.

### 4.3 Test retrieval in the console

KB → **Test knowledge base** → pick a Claude Haiku model → ask:

> What is the routing for a grant-funded student hire?

You should get a grounded answer with citations pointing at your JSONL
chunks. Copy the **Knowledge base ID** (e.g. `ABCDEFGHIJ`) — you need it in
Phase 5.

Also copy the **model ARN** for the model you picked from the model card, e.g.
`arn:aws:bedrock:us-west-2::foundation-model/anthropic.claude-3-5-haiku-20241022-v1:0`.
Newer Haiku IDs will exist by the time you read this — pick the current
cheapest one in the console.

---

## Phase 5 — Query API (Lambda + API Gateway)

One Lambda calls `RetrieveAndGenerate`, wrapped in an HTTP API.

### 5.1 Query Lambda code — `lambda_query/handler.py`

```python
import json
import os
import boto3

bedrock = boto3.client("bedrock-agent-runtime")

KB_ID = os.environ["KB_ID"]
MODEL_ARN = os.environ["MODEL_ARN"]

SYSTEM_PROMPT = (
    "You are the NSME Student Hiring Assistant. Only answer using the provided sources. "
    "If evidence is weak, missing, or conflicting, or if the question is about an individual "
    "student's employment, background check clearance, or payroll status, respond exactly: "
    "'This question requires human review.' Do not invent policy. Always cite the source document."
)


def cors():
    return {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "content-type",
        "Access-Control-Allow-Methods": "POST,OPTIONS",
    }


def lambda_handler(event, context):
    if event.get("requestContext", {}).get("http", {}).get("method") == "OPTIONS":
        return {"statusCode": 204, "headers": cors(), "body": ""}

    try:
        body = json.loads(event.get("body") or "{}")
        question = (body.get("question") or "").strip()
        if not question:
            return {
                "statusCode": 400,
                "headers": cors(),
                "body": json.dumps({"error": "question is required"}),
            }

        response = bedrock.retrieve_and_generate(
            input={"text": question},
            retrieveAndGenerateConfiguration={
                "type": "KNOWLEDGE_BASE",
                "knowledgeBaseConfiguration": {
                    "knowledgeBaseId": KB_ID,
                    "modelArn": MODEL_ARN,
                    "generationConfiguration": {
                        "promptTemplate": {
                            "textPromptTemplate": (
                                SYSTEM_PROMPT
                                + "\n\n$search_results$\n\nUser question: $query$"
                            )
                        }
                    },
                    "retrievalConfiguration": {
                        "vectorSearchConfiguration": {"numberOfResults": 5}
                    },
                },
            },
        )

        citations = []
        for c in response.get("citations", []):
            for ref in c.get("retrievedReferences", []):
                loc = ref.get("location", {}).get("s3Location", {}).get("uri")
                citations.append({
                    "source": loc,
                    "snippet": ref.get("content", {}).get("text", "")[:400],
                })

        return {
            "statusCode": 200,
            "headers": {**cors(), "content-type": "application/json"},
            "body": json.dumps({
                "answer": response["output"]["text"],
                "citations": citations,
                "session_id": response.get("sessionId"),
            }),
        }
    except Exception as e:
        return {
            "statusCode": 500,
            "headers": cors(),
            "body": json.dumps({"error": str(e)}),
        }
```

### 5.2 Query Lambda permissions — `query-policy.json`

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "bedrock:RetrieveAndGenerate",
        "bedrock:Retrieve",
        "bedrock:InvokeModel"
      ],
      "Resource": "*"
    }
  ]
}
```

```bash
aws iam put-role-policy --role-name nsme-lambda-query-role \
  --policy-name query --policy-document file://query-policy.json
```

### 5.3 Deploy the Lambda

```bash
cd lambda_query && zip -r ../query.zip . && cd ..

aws lambda create-function \
  --function-name nsme-query \
  --runtime python3.12 \
  --handler handler.lambda_handler \
  --role arn:aws:iam::$ACCOUNT_ID:role/nsme-lambda-query-role \
  --zip-file fileb://query.zip \
  --timeout 30 --memory-size 512 \
  --environment "Variables={KB_ID=<KB_ID>,MODEL_ARN=<MODEL_ARN>}"
```

### 5.4 API Gateway HTTP API

```bash
API_ID=$(aws apigatewayv2 create-api \
  --name nsme-hiring-api \
  --protocol-type HTTP \
  --target arn:aws:lambda:$AWS_REGION:$ACCOUNT_ID:function:nsme-query \
  --cors-configuration AllowOrigins="*",AllowMethods="POST,OPTIONS",AllowHeaders="content-type" \
  --query ApiId --output text)

aws lambda add-permission \
  --function-name nsme-query \
  --statement-id apigw-invoke \
  --action lambda:InvokeFunction \
  --principal apigateway.amazonaws.com \
  --source-arn "arn:aws:execute-api:$AWS_REGION:$ACCOUNT_ID:$API_ID/*/*"

echo "https://$API_ID.execute-api.$AWS_REGION.amazonaws.com/"
```

### 5.5 Smoke test

```bash
curl -sX POST "https://$API_ID.execute-api.$AWS_REGION.amazonaws.com/" \
  -H "content-type: application/json" \
  -d '{"question":"What is the routing for a grant-funded student hire?"}' | jq
```

Expected shape:

```json
{
  "answer": "For grant-funded hires ...",
  "citations": [{"source": "s3://processed-.../chunks/Appendix_C_.jsonl", "snippet": "..."}],
  "session_id": "..."
}
```

Before sharing the URL, add an API key or Cognito authorizer — HTTP APIs are
public by default.

---

## Phase 6 — Point the Streamlit frontend at the API

Minimal change to `app.py`: keep the classifier and review queue local, but
replace the local `retrieve` + `build_answer` block with a call to the API.

```python
# In chat_page(), after the classification checks, replace the try/except that
# calls retrieve/build_answer with:
import os
import requests

API_URL = os.environ["NSME_API_URL"]

resp = requests.post(API_URL, json={"question": question}, timeout=30).json()

render_answer({
    "answer": resp.get("answer", ""),
    "confidence": "high" if resp.get("citations") else "low",
    "citations": [
        {
            "document_name": c["source"].rsplit("/", 1)[-1],
            "page_number": None,
            "section": "",
            "score": "",
        }
        for c in resp.get("citations", [])
    ],
})
```

Add `requests` to `requirements.txt`, set `NSME_API_URL` in `.env`, and the
existing Streamlit pages (Chat / Admin Upload / Human Review Queue /
Architecture) all keep working.

For a fully AWS-hosted UI, replace Streamlit with a static React or plain
HTML+JS page on S3 + CloudFront calling the same API.

---

## Phase 7 — DynamoDB review queue

Replace `data/human_review_queue.json`.

```bash
aws dynamodb create-table \
  --table-name nsme-review-queue \
  --attribute-definitions AttributeName=ticket_id,AttributeType=S \
  --key-schema AttributeName=ticket_id,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST
```

Add these actions on `arn:aws:dynamodb:us-west-2:<ACCOUNT_ID>:table/nsme-review-queue`
to the query Lambda role (or a new role if the admin UI runs elsewhere):
`dynamodb:PutItem`, `GetItem`, `UpdateItem`, `Scan`.

Swap the `load_review_queue`/`save_review_queue`/`create_escalation` bodies in
`app.py` for `boto3.resource("dynamodb").Table("nsme-review-queue")` calls.
Ticket schema stays the same as today.

---

## Phase 8 — Observability + guardrails

- **CloudWatch Logs.** Every Lambda already logs. Create a metric filter on the
  literal `ERROR` and an alarm on `Sum >= 1 over 5 minutes`.
- **Bedrock Guardrails.** Console → Bedrock → Guardrails. Enable PII redaction
  (SSN, phone, email, name), block sensitive topics (legal, medical, personal
  employment decisions), and attach the guardrail ARN via
  `guardrailConfiguration` on the `retrieve_and_generate` call.
- **S3 access logs.** Turn on server access logging on both buckets pointed at
  a third `logs-$SUFFIX` bucket.
- **Budget alarm.** Verify the Phase 0.4 alarm actually fires on test spend.
- **KMS (optional).** Swap `SSEAlgorithm=AES256` for `aws:kms` with a customer
  managed key if this ever holds anything close to real PII.

---

## Verification checklist

- [ ] Uploading a new PDF to `s3://raw-<SUFFIX>/inbox/` produces chunks in
      `s3://processed-<SUFFIX>/chunks/` within 2 minutes.
- [ ] KB sync completes green after new chunks appear.
- [ ] `curl` against the API returns a grounded answer with citations for the
      five demo questions in `docs/test_questions.md`.
- [ ] Individual-student questions come back as
      `This question requires human review.` and produce a DynamoDB row.
- [ ] CloudWatch shows no `ERROR` entries during a happy-path run.
- [ ] Budget alarm at $10 is armed and the confirmation email is confirmed.

---

## Teardown (avoid the OpenSearch Serverless bill)

When you are not actively demoing:

```bash
aws bedrock-agent delete-knowledge-base --knowledge-base-id <KB_ID>
```

Then, in the OpenSearch Serverless console, delete the **collection** — this
is the single biggest recurring cost. S3, Lambda, DynamoDB, and API Gateway
can all sit idle for pennies.
