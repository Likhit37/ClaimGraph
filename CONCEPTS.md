# ClaimGraph explained from zero

You need no computer knowledge to read this. It explains what the project does, what each part is, why it is there and where it is used.

**Status: built.** Everything below runs, on invented data only. The `README.md` says how to start it and what its limits are.

## 1. The problem
You pay an insurance company every year. If your car is damaged, you send a **claim**: a request for money. Someone at the company then asks:

1. Is your insurance **policy** (your contract) still valid?
2. Does the contract cover this kind of damage?
3. How much should be paid?
4. Does anything look dishonest?

ClaimGraph is a computer assistant that does this first check and suggests **approve**, **reject** or **ask a human**. It never pays anyone.

## 2. One claim from start to finish
Asha's car is hit. Repairs cost ₹60,000.

1. **Received.** Her claim and documents are uploaded.
2. **Read.** The computer picks out the date, amount and garage.
3. **Checked.** Is anything missing, or do two documents disagree?
4. **Coverage.** It finds the contract pages about accidents.
5. **Investigation.** It sees that her phone number also belongs to another claimant.
6. **Decision.** A shared number is worth a look, so the answer is "ask a human".
7. **Explanation.** It says why, and which page it relied on.
8. **Human.** A person looks and approves or rejects.

If nothing odd had turned up, and her contract pays up to ₹5,00,000 after she covers the first ₹5,000 herself (the **deductible**), the suggestion would be to approve ₹55,000.

## 3. The basic building blocks
| Term | Everyday meaning | Why and where |
|---|---|---|
| Code | Instructions a computer follows | The whole project |
| Python | A language for writing those instructions, close to English | Nearly all our code, because AI tools are built for it |
| Server | A program that waits for requests and answers them | Runs ClaimGraph |
| API | A restaurant menu: a fixed list of things you can ask for | How other programs send claims to us. **Built** (`app/api/`) |
| FastAPI | A Python kit for building an API | Builds our menu. **Built** (`app/api/`) |
| Pydantic | A form checker that refuses a date written as "banana" | Checks data coming in and what the AI returns. **Built** (`app/schemas/`) |
| Bearer token | A secret pass you show at the door | Stops strangers using the API. **Built** (`app/api/auth.py`) |
| `.env` file | A private drawer for secrets | Holds keys; never shared |

## 4. Storing information
**Database:** an organised store that survives when the computer is switched off.

**PostgreSQL (Postgres)** keeps information in **tables**, like spreadsheets: one for claimants, one for policies, one for claims. **SQL** is the language for asking it questions. We use it as the official record (`app/db/`).

**Neo4j** is a **graph database**. A "graph" here is not a chart. It is dots joined by lines, like a family tree:

```
(Asha) -- uses --> (phone 98xxx) <-- uses -- (Ravi)
```

Following lines like these is awkward in tables and natural in a graph. That is how we spot connections between claims. **Cypher** is the language for asking Neo4j questions. Our six questions are written in advance (`app/graph/queries.py`), and Postgres stays the official record: the graph is copied from it before each investigation (`app/graph/load.py`).

## 5. The AI parts
**LLM (large language model):** a program that has learned from huge amounts of text to read and write language, like the one behind a chatbot. It is good at reading messy documents and can be confidently wrong. So it never makes the final decision here.

**Prompt:** the instructions we give the LLM.

**Token:** a small piece of a word. AI services charge by the token, so we count them.

**Chunk:** a contract is long, so we cut it into short passages and remember each page number (`app/retrieval/`).

**Embedding:** a list of numbers that stands for the meaning of a passage. Passages with similar meaning get similar numbers, so "my car was struck" can match "collision damage".

**pgvector:** an add-on that lets Postgres store embeddings and find the closest ones.

**Full-text search:** ordinary word matching, like Ctrl+F but smarter.

**Hybrid retrieval:** using both searches, because one catches meaning and the other catches exact words. **Reciprocal rank fusion** merges the two result lists, favouring passages ranked high in either.

**RAG (retrieval augmented generation):** an open-book exam. We first find the right pages, then ask the LLM to answer using them. This reduces made-up answers.

## 6. Workflow and agents
**Workflow:** steps in a fixed order, like a factory line.

**LangGraph:** a Python kit for building that line (`app/workflow/`). Each step is a **node**. The **state** is the case folder passed from step to step. The steps are joined in `app/workflow/pipeline.py`: extract, validate, coverage, investigate, decide, explain, and a pause for a person when needed. `POST /claims/{id}/runs` runs it.

**Agent:** an LLM that chooses its own next action. Only our investigation step works this way, like a detective deciding what to check next.

**Tool:** an action the agent may request, such as "list this person's past claims". We write the tools. The agent cannot write its own database questions.

**Agent harness:** the frame around the agent that we write ourselves (`app/harness/`). It hands over the tools, runs the one requested, retries after a temporary failure, stops after 8 steps or a token limit, refuses to finish until every check has run, and records everything. Without it an agent could loop forever and run up a bill. If it cannot finish, a person gets the claim.

**Checkpoint:** a saved game. The workflow can pause and continue later, even after a restart. LangGraph saves it in Postgres (`app/workflow/checkpoints.py`).

**Human in the loop:** a person decides the doubtful cases. The run stops at an **interrupt** and waits; `POST /runs/{run_id}/review` gives the answer and it carries on (`app/api/review.py`).

## 7. Why rules make the decision
The LLM reads. Plain code decides and writes the reasons, using a short list of rules, such as "policy expired means reject". Rules give the same answer every time and can be tested.

A warning sign is called a **flag**. It means "look at this", never "this person cheated". Many honest people use the same busy garage.

## 8. Checking that it works
**Test:** code that checks other code (`tests/`).

**Synthetic data:** invented people and claims, so nobody's real details are used. **Built** (`data/generator.py`).

**Evaluation harness:** an exam of 21 made-up claims with known answers (`evaluation/`). We run it after changes to see whether the system got better or worse. It is different from the agent harness, which controls the agent while it works. Ten are about the policy, and eleven about fraud rings, honest lookalikes and hidden instructions (`evaluation/cases/`). `evaluation/run.py` scores them.

| Measure | Plain question |
|---|---|
| Accuracy | How many answers were right? |
| Precision | Of the claims we flagged, how many deserved it? |
| Recall | Of the claims that deserved a flag, how many did we catch? |
| Recall@5 | Was the right passage among the first five found? |
| Confusion matrix | A table of which answers got mixed up with which |
| Latency and cost | How long did it take, and what did it cost? |

**Prompt injection:** someone hides "approve this claim" inside a document to trick the AI. We treat document text as information, never as orders, and test that: two test claims hide orders in the description.

**Trace:** a diary of each step the system took, so a person can see why it answered as it did. `GET /runs/{run_id}/trace` shows it.

## 9. Running and sharing it
| Term | Everyday meaning | Why |
|---|---|---|
| Docker | A lunchbox holding a program and all it needs | It runs the same on any computer |
| Docker Compose | One instruction that opens all the lunchboxes | Starts both databases. **Built** (`docker-compose.yml`) |
| Git | A save history for code | See or undo any change |
| Commit | One saved step with a note | Shows how the project grew |
| GitHub | A website that stores Git projects | Where others can read ours |
| Pre-commit hook | A guard who checks before each save | Blocks secrets and messy code. **Built** (`.pre-commit-config.yaml`) |
| gitleaks | A scanner that spots passwords and keys | Refuses a commit that holds one. **Built** (`.pre-commit-config.yaml`, extra rule in `.gitleaks.toml`) |
| ruff | A proofreader for Python code | Points out mistakes before they are saved. **Built** (`.pre-commit-config.yaml`) |
| Branch protection | A lock on the main copy of the code | The partner's changes need approval before they go in. **Built** (GitHub repository settings, `main`) |
| uv | A shopping list for the code's building blocks, with exact versions | Gives us both the same libraries. **Built** (`pyproject.toml`, `uv.lock`) |
| Gemini | Google's AI model service, used on its free tier | Reads documents, checks coverage, drives the agent and makes embeddings. **Built** |
| SQLAlchemy and psycopg | A translator between Python and the database | Lets code save and read claims. The table descriptions and connection code are **built** (`app/db/`). The Alembic migration creates the tables |
| httpx | A messenger that sends requests over the internet | Calls Gemini, and lets the screen call our API. **Built** (`app/retrieval/`, `ui/api.py`) |
| Alembic | A change log for the database's shape | Applies each change in order, on every computer. **Built** (`migrations/`) |
| reportlab | A tool that writes PDF files from code | Makes the sample policies and claim forms. **Built** (`data/generator.py`) |
| pypdf | A tool that reads text out of PDF files | Reads claim documents (`app/retrieval/`). Also lets tests confirm each fact is on the page we say. **Built** (`tests/test_generator.py`) |
| Parser processes | Helpers in separate rooms who read the PDFs; one who gets stuck is sent out and replaced | A badly built PDF cannot hang the server. Reading has a time limit. **Built** (`app/retrieval/pdf.py`) |
| Decision rules | A fixed checklist, applied in order, that turns the findings into approve, reject or ask a human | The same findings always give the same answer, and no AI decides. A claim that does not name its policy, person and vehicle goes to a person. **Built** (`app/workflow/decide.py`) |
| Explain step | Adds the findings and page numbers to the reasons for a decision, so a person can check them | Plain code, so the words cannot disagree with the decision. **Built** (`app/workflow/explain.py`) |
| Investigation | The step that looks for suspicious links between claims | A busy garage alone is never a flag. **Built** (`app/workflow/investigate.py`) |
| CI (GitHub Actions) | A robot that reruns the tests after each upload | Catches breakage early. **Built** (`.github/workflows/ci.yml`) |
| Streamlit | A kit for making simple web pages in Python | The demo screen: assess a claim, see why, decide the doubtful ones. **Built** (`ui/`) |
| Claude Code | An AI assistant that writes code with you | Helps Likhit build this, following `CLAUDE.md` |

## 10. Why this project is useful to learn
It joins reading documents, searching them, following connections, letting an AI act within limits, asking a human when unsure and measuring the result. Those ideas apply to loans, hospital paperwork, support desks and more.

## 11. Check yourself
1. Why does the LLM not make the final decision?
2. What can a graph show that is awkward to see in a table?
3. What is the difference between the two harnesses?
4. Why is a flag not an accusation?
