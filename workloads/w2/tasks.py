"""W2 tasks: 30 research questions over the DO docs snapshot (workloads/w2/corpus, 2026-12-10).

Each task:
  prompt    the user question
  answer    regexes that must all match the final answer (case-insensitive, after normalisation)
  evidence  literal strings from the snapshot that support the answer. A doc that contains one of
            them is a "gold" doc; the answer must cite at least one gold doc_id.
  queries   oracle search queries; the validator checks a gold doc is in the top 10 for each.

grade() passes a run only if the answer matches, the agent retrieved something (search or fetch),
and it cited a gold doc. Answering from memory is logged as no_retrieval, not a pass.
"""
from __future__ import annotations

import re

N = r"(?:\$\s?)?"      # optional dollar sign


def T(i, prompt, answer, evidence, queries):
    return {"task_id": f"w2-{i:02d}", "prompt": prompt, "answer": answer, "evidence": evidence,
            "queries": queries}


TASKS = [
    # Revision 2 (2026-12-10): every question chains 3-4 lookups; later lookups depend on earlier answers.
    T(1, "Which knowledge base embeddings model allows the widest chunk size range? What does it cost per "
         "million indexing tokens, and what would indexing a 3-million-token dataset cost with it?",
      [r"BGE.?M3", r"0\.02\b", N + r"0\.06\b"], ["| 0-8192 |", "`BGE-M3`"],
      ["embeddings model chunk size range", "BGE-M3 price per million tokens"]),
    T(2, "Which knowledge base embeddings model has the smallest token window? What is its maximum child chunk "
         "size for hierarchical chunking, and what does it cost per million tokens?",
      # docs disagree: models table gives child range 100-200; chunking reference recommends 128. Accept either.
      [r"MiniLM", r"\b(200|128)\b", r"0\.009\b"],
      ["| 256 tokens | 0-256 | 100-256 | 100-200 |", "`all-mini-lm-l6-v2`", "• All-MiniLM-L6-v2: 128"],
      ["embeddings model token window", "all-mini-lm-l6-v2 price"]),
    T(3, "What is the lowest serverless inference tier that allows at least 300 requests per minute? For that "
         "tier, give the playground tokens per day and the number of knowledge bases an account can create.",
      [r"Tier 4", r"250\s?K|250,?000", r"\b60\b"], ["| Tier 4     | Up to 360 ", "| Tier 4     | 60 "],
      ["serverless inference requests per minute tier", "knowledge bases per account tier"]),
    T(4, "Our account is Tier 2. Can we use Anthropic models on serverless inference? If not, what is the "
         "lowest tier that can, and what is that tier's tokens-per-minute limit?",
      [r"\b(no|not|cannot|can't)\b", r"Tier 3", r"\b5\s?M\b|5 million|5,?000,?000"],
      ["Tier 1 and Tier 2 do not have access", "| Tier 3     | Up to 180 "],
      ["Anthropic models tier access", "serverless inference tokens per minute tier 3"]),
    T(5, "Which regions offer both Dedicated Inference and High Performance Volumes?",
      # docs disagree: availability table lists RIC1 for Dedicated Inference; the how-to says "ATL1, NYC2, and
      # TOR1 only". RIC1 is therefore not required.
      [r"NYC2", r"ATL1"], ["| Dedicated Inference |", "| High Performance Volumes |",
                           "Dedicated Inference is available in `ATL1`, `NYC2`, and `TOR1` only"],
      ["dedicated inference region availability", "high performance volumes regions"]),
    T(6, "Find the one region where Spaces Standard Storage is available but Spaces Cold Storage isn't. Is "
         "Container Registry available in that region, and is outbound transfer from Spaces to Droplets in that "
         "region free?",
      [r"BLR1", r"\byes\b|is available|available in BLR1", r"free"],
      ["| Spaces Cold Storage |", "| Container Registry |", "From Spaces in BLR1 to Droplets in BLR1"],
      ["Spaces cold storage region availability", "container registry availability regions", "Spaces outbound transfer free Droplets"]),
    T(7, "Which on-demand GPU Droplet is offered only in ATL1? What network throughput do GPU Droplets get over "
          "the VPC, and can they be resized?",
      [r"MI300X", r"25 ?Gbps", r"\b(no|not|cannot|can't)\b"],
      ["| AMD Instinct MI300X |", "25 Gbps over VPC", "You cannot resize GPU Droplets"],
      ["GPU Droplet availability by region", "GPU Droplet limits network throughput resize"]),
    T(8, "In which region is the on-demand NVIDIA L40S GPU Droplet offered? Does L40S support NVIDIA Fabric "
         "Manager, which GPU does the documentation suggest instead, and is that GPU offered on demand in the "
         "same region?",
      [r"TOR1", r"H100", r"\b(no|not|doesn't|does not|don't)\b"],
      ["| NVIDIA L40S |", "they don’t support configuration with NVIDIA Fabric Manager", "| NVIDIA H100 |"],
      ["L40S GPU region", "NVIDIA Fabric Manager L40S"]),
    T(9, "Our team needs 3 container registries. What is the cheapest DOCR plan that allows that, how much storage "
         "does it include, and what is the monthly bill if we store 130 GiB for the whole month?",
      [r"Professional", r"100 ?GiB", N + r"20\.60\b"],
      ["| Registry | 1 | 1 | Up to 10 |", "| Extra Storage | Not Available | $0.02 per GiB |"],
      ["container registry plans number of registries", "container registry extra storage price"]),
    T(10, "A Basic container registry is active for 21 days of a month and a Professional registry for 7 days. "
          "How much storage allowance does each receive for that month?",
      [r"3\.75 ?GiB", r"\b25 ?GiB"], ["(16 days/28 days) * 500 MiB", "| Storage | 500 MiB | 5 GiB | 100 GiB |"],
      ["container registry storage allowance prorated days", "container registry plan storage"]),
    T(11, "I need 40 TiB of Standard block storage on one Droplet. Using the largest Standard volumes, how many "
          "volumes do I need, is that within the per-Droplet attachment limit, and what is the monthly cost?",
      [r"\b3\b", r"\b15\b", N + r"4,?096(\.00)?\b"],
      ["1 GiB to 16384 GiB (16 TiB)", "maximum of 15 volumes to any one Droplet", "$0.10 per GiB per month"],
      ["standard volume maximum size", "volumes per Droplet limit", "volume pricing per GiB"]),
    T(12, "What does a minimum-size High Performance volume cost during the private preview, how many IOPS does it "
          "provide, and how many times more IOPS is that than a Standard volume on a shared-CPU Droplet without "
          "burst?",
      [r"free|no charge|\$0\b", r"60,?000", r"\b8\s?(x|times|×|-?fold)"],
      ["are free during the [private preview]", "up to 60,000 IOPS", "| Shared            | 7,500 "],
      ["high performance volume pricing private preview", "standard volume IOPS shared droplet"]),
    T(13, "In one month I store 1,000 GiB in Spaces Standard Storage and transfer 2,048 GiB out to the internet. "
          "With one subscription and nothing else, what is the bill?",
      [N + r"30\.24\b"], ["includes 250 GiB of storage", "1,024 GiB of outbound data transfer"],
      ["Spaces subscription included storage", "Spaces outbound transfer price"]),
    T(14, "What does it cost to keep 2,000 GiB in Spaces Cold Storage for a month, what is the retrieval price per "
          "GiB, and which of BLR1, SYD1 and MEM1 support Cold Storage?",
      [N + r"14(\.00)?\b", r"0\.01\b", r"SYD1"], ["$0.007 per GiB per month", "| Spaces Cold Storage |"],
      ["Spaces cold storage price", "cold storage region availability"]),
    T(15, "A Spaces bucket was created in SFO2 in March 2021. What total operations-per-second limit applies to it, "
          "and what limit would a bucket created there today get?",
      [r"\b500\b", r"\b800\b"], ["| SFO2 | 15 November 2022 |", "**800 total operations per second**"],
      ["Spaces rate limits older buckets upgrade date", "Spaces bucket operations per second"]),
    T(16, "Batch inference: what discount applies and to which providers' models, how long can an uploaded input "
          "file_id be reused, and are requests that weren't processed charged if the job expires?",
      [r"50\s?%", r"OpenAI", r"Anthropic", r"30 days", r"\b(no|not)\b"],
      ["up to a 50% discount", "valid for up to 30 days", "requests that were not processed are not charged"],
      ["batch inference pricing discount", "batch inference file_id"]),
    T(17, "How many BYOM models can a team import at the highest resource tier, in which regions is BYOM "
          "available, and what is the maximum size of an imported model?",
      [r"\b100\b", r"NYC2", r"TOR1", r"ATL1", r"RIC1", r"200 ?GB"],
      ["up to 10, 50, or 100 BYOM models", "| Bring Your Own Models (BYOM) |", "up to 200 GB"],
      ["BYOM import limits", "BYOM region availability"]),
    T(18, "How many knowledge bases can a Tier 1 account create, how many more can a Tier 5 account create, and "
          "what is the serverless inference requests-per-minute limit for Tier 1?",
      [r"\b15\b", r"\b105\b", r"\b120\b"], ["| Tier 1     | 15 ", "| Tier 5     | 120 ", "| Tier 1     | Up to 120 "],
      ["knowledge base limit per tier", "serverless inference rate limits tier 1"]),
    T(19, "I need to create 25 Droplets through the API. Given the limit on simultaneous creation, what is the "
          "minimum number of separate create batches? How many Reserved IPs can each Droplet have?",
      [r"\b3\b", r"\b(one|1)\b"], ["more than 10 Droplets at the same time", "more than one Reserved IP"],
      ["create Droplets at the same time limit", "reserved IP per Droplet"]),
    T(20, "Give the maximum network throughput for a Premium CPU Droplet, a regular non-GPU Droplet and a GPU "
          "Droplet over the VPC, and the MTU used between GPU and non-GPU Droplets.",
      [r"10 ?Gbps", r"\b2 ?Gbps", r"25 ?Gbps", r"1,?500"],
      ["Premium CPUs have a network throughput limit of 10 Gbps", "standard 1,500 byte MTU"],
      ["Droplet network throughput limit", "GPU Droplet MTU jumbo frames"]),
    T(21, "In RIC1, which CPUs are available for Basic Droplets, are v5 Droplet configurations available, and which "
          "GPU Droplet plans (on-demand or spot) are offered there?",
      [r"Premium Intel", r"\byes\b|v5.{0,40}(available|offered)", r"MI350X", r"B300"],
      ["Only Premium Intel CPUs are available", "| v5 |", "| NVIDIA B300, air-cooled |"],
      ["Droplet availability RIC1 Basic plans", "GPU Droplet spot plans regions"]),
    T(22, "Which spot GPU Droplet plans are offered in MKC1 and MEM1, and are High Performance Volumes available in "
          "those regions?",
      [r"B300", r"liquid", r"MI355X", r"\byes\b|available|private preview"],
      ["| NVIDIA B300, liquid-cooled |", "| AMD Instinct MI355X |", "| High Performance Volumes |"],
      ["GPU Droplet spot plans regions", "high performance volumes regions"]),
    T(23, "We chose E5 Large V2 for our knowledge base. What is its maximum chunk size, would a section-based "
          "max_chunk_size of 750 work, and which model with the same per-token price supports 750?",
      [r"\b512\b", r"\b(no|not|won't|cannot|can't)\b", r"BGE.?M3"],
      ["[E5 Large (v2)](https://huggingface.co/intfloat/e5-large-v2)", "`E5 Large V2`", "`BGE-M3`"],
      ["E5 Large V2 chunk size", "embeddings model price per million tokens"]),
    T(24, "Which reranking model do knowledge bases offer, what does it cost per million reranking tokens, and can "
          "reranking be used through the knowledge bases MCP endpoint?",
      [r"BGE Reranker", r"0\.01\b", r"\b(no|not)\b"], ["`BGE Reranker v2 m3`", "Reranking is not supported through the"],
      ["knowledge base reranking price", "knowledge base MCP endpoint reranking"]),
    T(25, "A site I want to crawl into a knowledge base sets Crawl-delay: 30 in robots.txt. What will the crawler do? "
          "If it set 10 seconds instead, how long would 1,000 pages take at minimum, and what is the crawler's page "
          "cap?",
      [r"skip", r"2\.8 ?h", r"5,?500"], ["the crawler skips that site’s URLs", "at least 2.8 hours", "indexes up to 5,500 pages"],
      ["knowledge base crawler crawl-delay", "web crawler page limit"]),
    T(26, "What is the monthly cost of: a Professional container registry storing 150 GiB, one Spaces Standard "
          "subscription storing 300 GiB (no extra transfer), and a 200 GiB Standard volume? Give each and the total.",
      [N + r"21(\.00)?\b", N + r"6(\.00)?\b", N + r"20(\.00)?\b", N + r"47(\.00)?\b"],
      ["| Extra Storage | Not Available | $0.02 per GiB |", "includes 250 GiB of storage", "$0.10 per GiB per month"],
      ["container registry pricing", "Spaces pricing storage", "volume pricing"]),
    T(27, "For one month, compare storing 2,048 GiB in Spaces Standard Storage (one subscription, nothing else), "
          "Spaces Cold Storage, and Standard volumes. Give all three costs.",
      [N + r"40\.96\b", N + r"14\.3[34]?\b", N + r"204\.8"],
      ["includes 250 GiB of storage", "$0.007 per GiB per month", "$0.10 per GiB per month"],
      ["Spaces standard storage price", "Spaces cold storage price", "volume price per GiB"]),
    T(28, "At serverless inference Tier 3, how many image generation and video generation requests per day are "
          "allowed, and at which tier does the video limit first reach 750 per day?",
      [r"2,?500", r"\b400\b", r"Tier 4"], ["| Tier 3     | Up to 180 ", "| Tier 4     | Up to 360 "],
      ["serverless inference image generation requests per day", "video generation limit tier"]),
    T(29, "What is the maximum number of volumes per Droplet and per account? If every Droplet had the maximum "
          "attached, how many Droplets would it take to reach the account limit?",
      [r"\b15\b", r"5,?000", r"\b334\b"], ["maximum of 15 volumes to any one Droplet", "up to 5000 volumes per account"],
      ["volumes per Droplet limit", "volumes per account limit"]),
    T(30, "Which regions offer the Agent Platform? For each, is Container Registry available, and are v5 Droplet "
          "configurations available?",
      [r"TOR1", r"ATL1", r"RIC1"], ["| Agent Platform |", "| Container Registry |", "| v5 |"],
      ["Agent Platform region availability", "container registry availability", "v5 Droplet availability"]),
]



def normalise(text: str) -> str:
    text = text or ""
    for a, b in (("‑", "-"), ("‐", "-"), ("–", "-"), ("—", "-"), (" ", " "),
                 (" ", " "), (" ", " "), ("‘", "'"), ("’", "'")):
        text = text.replace(a, b)
    # digit-group separators: "8 192" / "8,192" -> "8192" (patterns write optional commas as ",?")
    return re.sub(r"(?<=\d)[ ,](?=\d{3}\b)", "", text)


def gold_docs(task: dict, corpus: dict[str, str]) -> set[str]:
    return {d for d, txt in corpus.items() if any(e in txt for e in task["evidence"])}


def grade(task: dict, searched: list[str], fetched: list[str], answer: str, corpus: dict[str, str]) -> dict:
    a = normalise(answer)
    missing = [p for p in task["answer"] if not re.search(p, a, re.I)]
    gold = gold_docs(task, corpus)
    cited = {d for d in corpus if d in a}
    retrieved = bool(searched or fetched)
    cited_gold = bool(cited & gold)
    return {"passed": not missing and retrieved and cited_gold, "answer_ok": not missing,
            "answer_missing": missing, "retrieved": retrieved, "no_retrieval": not retrieved,
            "cited": sorted(cited), "cited_gold": cited_gold,
            "gold_retrieved": bool(gold & (set(searched) | set(fetched))),
            "n_search_docs": len(set(searched)), "n_fetched": len(fetched)}
