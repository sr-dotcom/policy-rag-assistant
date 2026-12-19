# Chapter 01 — Problem & Users

**Course:** DSBA 6010 / ITIS 6010, Spring 2026, Group 10  
**Authors:** Naga Sathwik Reddy Gona, Esha Mattoo

---

## The friction

A UNC Charlotte student on academic probation needs to know whether
three Cs in major courses will push them into suspension. The answer
exists in the Academic Standing policy. Reaching it requires knowing
to search the Provost's website, finding the right policy page out of
dozens, and reading a document structured for legal precision rather
than question-answering. The policy defines thresholds by level
(undergraduate vs. graduate), by semester vs. cumulative GPA, and by
prior standing — and the relevant threshold for a specific student
may be in a table, a footnote, or a cross-reference to a different
document.

Students search by symptom: "I got a D in chemistry." The catalog
indexes by policy domain: "Academic Standing — Undergraduate —
Semester GPA Requirements." That vocabulary gap is the friction this
project addresses. The question is real; the answer is authoritative
and public; the path between them is longer than it should be.

The same friction applies to: when does the W grade deadline fall,
what GPA does the Dean's List require, can I retake a course to
replace the grade, what is the residency requirement for graduation,
can I audit a course without it affecting my GPA. Each of these has
a specific, citable answer somewhere in the policy corpus. None of
them are easy to locate without knowing where to look.

---

## Who this is for

**Undergraduate students** with practical questions about their own
academic situation. Common questions: probation thresholds, grade
replacement rules, withdrawal deadlines, Dean's List requirements,
graduation credit hour minimums.

**Graduate students** asking about policies that differ substantively
from undergraduate rules: continuous enrollment requirements,
time-to-degree limits, transfer credit conditions (minimum grade of B,
Graduate Academic Petition required), advisor approval requirements.
Seven of the 21 documents cover both levels. The others cover only one,
and the answers can differ — the system must distinguish between them.

**Advisors and staff** verifying their own understanding before giving
guidance to students. Each answer lists its sources, so they can open
the policy and check it.

---

## What "answer" must mean here

Three properties define an acceptable answer in this domain. These
constraints shaped the architecture more than any model choice.

**Cited.** Every factual claim must point to a specific source
document, section, and page anchor. Authority belongs to the official
policy, not to the system. An uncited answer to a policy question is
not a weaker answer — it is an unacceptable one. Chapter 04 — Tool
Calling covers how every answer starts with a search, and
Chapter 08 — System Architecture covers how the source list is built from
chunk metadata rather than from model output.

**Bounded.** The system must refuse questions it cannot answer from
the corpus rather than generating a plausible-sounding response. A
policy assistant that fabricates an answer to a question about
withdrawal deadlines causes direct harm — a student acts on bad
information. Chapter 09 — Evaluation documents how the golden test
cases check the not_found path.

**Audience-aware.** Undergraduate and graduate students are governed
by different policies, and the same question can have different
correct answers depending on the student's level. The system filters
retrieved chunks by an `applies_to` field (undergraduate / graduate /
both) and surfaces the relevant answer for the context. Chapter 06 —
RAG Pipeline covers the implementation.

---

## What this is not

Not a general university chatbot. The system has no knowledge of
parking, dining, housing, financial aid, immigration, campus
events, course content, or faculty-specific policies. The scope gate
refuses questions with common words for dining, housing, financial aid,
immigration and counseling, and names an office to ask. Other off-topic
questions reach Claude. The prompt tells it to send immigration questions
to the ISSO, and to answer "Not Found" when the documents have no answer.
Chapter 10 — Security covers where that boundary is and why it matters
for cost and safety.

Not a substitute for an advisor. The system surfaces what the policy
document says; it does not interpret the policy to a student's
specific circumstances, make exceptions, or give advice about which
option is better for a specific student's goals.

Not an official university service. The live demo at `policy.gnsr.dev`
is an unofficial educational project. Chapter 10 covers the legal
posture and the disclaimer treatment implemented in the frontend.

---

## Why this matters as engineering

RAG over a small, curated corpus is a tractable problem with a
forcing function: every answer must be traceable to a retrieved
source. That forcing function is not a feature — it is a constraint
that shaped every architectural decision in the chapters that follow.

The scope gate (Chapter 08), the assess phase, the citation contract,
the `not_found` path, the audience filter — all of these serve one
requirement: do not invent, and always cite. A general-purpose chatbot has none of these
requirements. The narrowness of the problem is what makes an honest,
bounded implementation achievable.

The original course proposal (M02) is preserved at
`docs/evidence/milestones/M02/M02-proposal.pdf`.
