# Usage examples

## Preparation plan

User: `Analyze my resume for a senior frontend role and give me the 10 questions I should prepare first.`

Respond with a short summary followed by prioritized, evidence-grounded questions, assessment
points, answer structure, and follow-ups.

## Resume plus job description

User: `Compare resume.pdf with jd.md and adjust the interview questions to the role.`

First identify supported, partial, and unsupported requirements. Then generate questions that
verify the strongest matches and important ambiguities.

## Local project questions and answers

User: `Inspect this repository and give me the 10 project questions an interviewer is most
likely to ask, with reference answers.`

Inspect the repository instructions, README, manifests, representative implementation paths,
tests, and configuration. Tie each question to repository evidence. Write a spoken reference
answer, then list evidence levels and missing details separately. Render every question using
the question-introduction plus four-section format in `answer-format.md`. Keep the complete
spoken response in section four and avoid repeating its full explanation in earlier sections.

## Internship rehearsal

User: `Generate questions and answers for this project. For the internship section, you may add
small plausible details for practice, but label them.`

Keep the technical core grounded in the repository and resume. Apply invented practice details
only to experience explicitly identified as an internship. Return every such detail under
`rehearsal_details`; do not invent precise metrics, production incidents, employers, or ownership.

## Mock interview

User: `Start a mock interview. Ask one question at a time and do not show the answer.`

Ask the highest-priority question. After the answer, give a natural interviewer follow-up rather
than a full evaluation unless the user asks to pause and review.

## Answer review

User: `Review my previous answer and tell me how to improve it.`

Apply the evaluation rubric. Build the improved outline only from facts already supplied by the
candidate.
