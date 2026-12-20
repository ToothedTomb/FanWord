"""Ready-made document templates, written as HTML and imported into FanWord runs."""

from __future__ import annotations

TEMPLATES: list[dict] = [
    {
        "key": "blank",
        "name": "Blank document",
        "blurb": "A clean page, infinite possibilities",
        "glyph": "□",
        "html": "",
    },
    {
        "key": "essay",
        "name": "Essay",
        "blurb": "Title, subtitle and structured sections",
        "glyph": "✎",
        "html": """
<h1 style="text-align:center">Your Essay Title</h1>
<p style="text-align:center;font-size:13pt;font-style:italic;color:#6f6e6b">A thoughtful subtitle goes here</p>
<p style="text-align:center;font-size:10pt;color:#6f6e6b">Your Name · Course · Date</p>
<h2>Introduction</h2>
<p>Open with a hook that draws the reader in. Introduce the central question of your essay and explain why it matters. End this paragraph with a clear thesis statement that maps the argument ahead.</p>
<p>Use FanWord's styles to keep the structure consistent: headings for sections, quotes for evidence, and captions for figures.</p>
<h2>Analysis</h2>
<p>Develop your argument one idea at a time. Support each claim with evidence and explain how that evidence proves your point.</p>
<blockquote>Use a quote block for a memorable passage that deserves emphasis. — Someone insightful</blockquote>
<p>Consider addressing a counterargument before concluding. This shows the reader that you have weighed multiple perspectives.</p>
<h2>Conclusion</h2>
<p>Restate your thesis in a new way, summarise the key points, and leave the reader with something to think about.</p>
""",
    },
    {
        "key": "letter",
        "name": "Cover letter",
        "blurb": "Polished letter layout, ready to personalise",
        "glyph": "✉",
        "html": """
<p style="text-align:right;color:#6f6e6b">Your Name<br>you@example.com<br>+1 555 0100</p>
<p style="color:#6f6e6b">[Date]</p>
<p>Dear Hiring Manager,</p>
<p>I am writing to express my enthusiasm for the <strong>[Job Title]</strong> position at <strong>[Company]</strong>. With a background in [your field] and a genuine passion for [relevant interest], I am confident that I can contribute meaningfully to your team.</p>
<p>In my current role at [Previous Company], I have [describe a key accomplishment with a measurable result]. I also [mention another relevant skill or experience] and enjoy collaborating with cross-functional teams to solve real problems.</p>
<p>What excites me most about [Company] is [specific reason tied to their mission or product]. I would welcome the opportunity to bring my skills in [skill one] and [skill two] to your organisation.</p>
<p>Thank you for your time and consideration. I look forward to the possibility of discussing how I can contribute to the team.</p>
<p>Warm regards,<br><strong>Your Name</strong></p>
""",
    },
    {
        "key": "meeting",
        "name": "Meeting notes",
        "blurb": "Agenda, decisions and action items",
        "glyph": "✓",
        "html": """
<h1>Meeting Notes</h1>
<p style="color:#6f6e6b"><strong>Date:</strong> [Date] &nbsp; · &nbsp; <strong>Attendees:</strong> [Names]</p>
<h2>Agenda</h2>
<ul><li>Welcome and context</li><li>Progress update</li><li>Key decisions</li><li>Next steps</li></ul>
<h2>Discussion</h2>
<p>Capture the important points discussed. Keep notes short and factual so they are easy to scan later.</p>
<h2>Decisions</h2>
<ul><li>Decision one — owner and rationale</li><li>Decision two — owner and rationale</li></ul>
<h2>Action items</h2>
<table><thead><tr><th>Action</th><th>Owner</th><th>Due</th></tr></thead><tbody>
<tr><td>Follow up on proposal</td><td>Alex</td><td>Friday</td></tr>
<tr><td>Share updated timeline</td><td>Sam</td><td>Next week</td></tr>
<tr><td>Schedule review meeting</td><td>Jordan</td><td>Tomorrow</td></tr>
</tbody></table>
""",
    },
    {
        "key": "project",
        "name": "Project plan",
        "blurb": "Goals, scope, milestones and risks",
        "glyph": "▦",
        "html": """
<h1>Project Plan</h1>
<p style="font-size:13pt;font-style:italic;color:#6f6e6b">Project name · Draft v0.1</p>
<h2>Overview</h2>
<p>Describe the purpose of the project in two or three sentences. What problem does it solve, and what does success look like?</p>
<h2>Goals</h2>
<ul><li>Primary goal and success metric</li><li>Secondary goal and success metric</li><li>Stretch goal</li></ul>
<h2>Scope</h2>
<p><strong>In scope:</strong> the deliverables included in this phase.<br><strong>Out of scope:</strong> items deliberately deferred so expectations stay clear.</p>
<h2>Milestones</h2>
<table><thead><tr><th>Milestone</th><th>Owner</th><th>Target date</th><th>Status</th></tr></thead><tbody>
<tr><td>Discovery &amp; research</td><td>—</td><td>Week 2</td><td>Planned</td></tr>
<tr><td>Design prototype</td><td>—</td><td>Week 4</td><td>Planned</td></tr>
<tr><td>Implementation</td><td>—</td><td>Week 8</td><td>Planned</td></tr>
<tr><td>Launch &amp; review</td><td>—</td><td>Week 10</td><td>Planned</td></tr>
</tbody></table>
<h2>Risks &amp; mitigation</h2>
<blockquote>Name the biggest risk, then describe how the team will reduce or respond to it.</blockquote>
""",
    },
    {
        "key": "resume",
        "name": "Resume",
        "blurb": "Experience, skills and education",
        "glyph": "★",
        "html": """
<h1 style="text-align:center">Your Name</h1>
<p style="text-align:center;color:#6f6e6b">your.email@example.com · (555) 010-0100 · City, Country · linkedin.com/in/you</p>
<h2>Professional summary</h2>
<p>Motivated professional with [X] years of experience in [field]. Known for [key strength] and for delivering [type of result] in collaborative environments.</p>
<h2>Experience</h2>
<p><strong>Job Title</strong> — Company Name &nbsp;·&nbsp; <em>2022 – Present</em></p>
<ul><li>Led [project or initiative], achieving [measurable outcome].</li><li>Collaborated with [teams] to deliver [result] on time.</li><li>Improved [process] by [specific action], reducing [metric] by [amount].</li></ul>
<p><strong>Previous Job Title</strong> — Company Name &nbsp;·&nbsp; <em>2019 – 2022</em></p>
<ul><li>Built [thing] that [impact].</li><li>Supported [stakeholders] and mentored [team members].</li></ul>
<h2>Skills</h2>
<ul><li><strong>Core:</strong> Skill one · Skill two · Skill three</li><li><strong>Tools:</strong> Tool one · Tool two · Tool three</li></ul>
<h2>Education</h2>
<p><strong>Degree, Major</strong> — University Name &nbsp;·&nbsp; <em>Year</em></p>
""",
    },
]


def template_by_key(key: str) -> dict:
    for template in TEMPLATES:
        if template["key"] == key:
            return template
    return TEMPLATES[0]
