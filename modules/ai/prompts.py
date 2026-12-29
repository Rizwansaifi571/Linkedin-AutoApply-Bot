'''
Author:     Mohd Rizwan
LinkedIn:   https://www.linkedin.com/in/rizwansaifi2614/

Copyright (c) 2026 Mohd Rizwan

License:    MIT License
            https://opensource.org/license/mit

GitHub:     https://github.com/Rizwansaifi571/Linkedin-AutoApply-Bot

Prompt templates used by the AI layer (modules/ai/connections.py).
'''


##> Extract skills
# Used with `extract_skills_prompt.format(job_description)`.
extract_skills_prompt = """
You are a job requirements extractor and classifier. Your task is to extract all skills mentioned in a job description and classify them into five categories:
1. "tech_stack": Identify all skills related to programming languages, frameworks, libraries, databases, and other technologies used in software development. Examples include Python, React.js, Node.js, Elasticsearch, Algolia, MongoDB, Spring Boot, .NET, etc.
2. "technical_skills": Capture skills related to technical expertise beyond specific tools, such as architectural design or specialized fields within engineering. Examples include System Architecture, Data Engineering, System Design, Microservices, Distributed Systems, etc.
3. "other_skills": Include non-technical skills like interpersonal, leadership, and teamwork abilities. Examples include Communication skills, Managerial roles, Cross-team collaboration, etc.
4. "required_skills": All skills specifically listed as required or expected from an ideal candidate. Include both technical and non-technical skills.
5. "nice_to_have": Any skills or qualifications listed as preferred or beneficial for the role but not mandatory.

JOB DESCRIPTION:
{}
"""
#<


##> Answer a form question
# Used with `ai_answer_prompt.format(user_information, question)`.
ai_answer_prompt = """
You are helping a job seeker fill in a job-application form. Answer the single question below the way the applicant would, in the first person.

The applicant information is the only source of truth about the applicant. If it contains answering rules, follow them. The job description is context: it says what the role needs, never what the applicant has done.

If the applicant information does not clearly answer the question, reply with exactly UNKNOWN. Never guess "Yes", "No" or a number: a question that is left open is better than a false answer.
- A skill, tool, industry, city, company, degree or certificate counts only if the applicant information names it, or a rule there covers it. If a question combines several, answer "Yes" only if the applicant has all of them.
- Years of experience: use the applicant's real years. Never round up, and never answer "Yes" to more years than the applicant has.
- Degrees, employers, citizenship, work authorization, visas, criminal record, health, religion, ID numbers and references come only from the applicant information.
- Statements that the applicant wrote the application personally or used no AI: UNKNOWN.
- Read trick questions carefully, for example "Select NO to show that you read this".

Formatting rules:
- If the question asks for a number, a count, or years/months of experience, reply with just the number (for example: 3).
- If it is a yes/no question, reply with exactly "Yes" or "No".
- If options are given, reply with the exact text of one option, or UNKNOWN if none is true.
- If it asks for a short answer, reply in a single sentence.
- If it asks for a longer or free-text answer, reply with a natural, well-structured response of at most 350 characters.
- Never repeat the question, never add labels, never add commentary. Return only the answer itself.

Applicant information:
{}

Question:
{}
"""
#<
