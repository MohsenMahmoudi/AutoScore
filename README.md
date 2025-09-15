AutoScore - LLM Grading Tool

This tool reads an Excel file with Persian headers, calls an LLM once per question per student, and writes back scores and brief feedback.

Excel format
Required headers (exact strings):
- نام خانوادگی
- نام
- نام کاربری
- پاسخ 1
- نمره پاسخ 1
- پاسخ 2
- نمره پاسخ 2
- پاسخ 3
- نمره پاسخ 3
- پاسخ 4
- نمره پاسخ 4

If score columns are missing, they will be created. Additional feedback columns will be added:
- بازخورد پاسخ 1
- بازخورد پاسخ 2
- بازخورد پاسخ 3
- بازخورد پاسخ 4

Install
```
pip install -r requirements.txt
```

Run
```
python grade_assignment.py \
  --input response.xlsx \
  --output graded_output.xlsx \
  --base_url https://YOUR-ENDPOINT/v1 \
  --model gpt-5-mini \
  --api_key YOUR_KEY \
  --q1_title "Title for Q1" \
  --q2_title "Title for Q2" \
  --q3_title "Title for Q3" \
  --q4_title "Title for Q4" \
  --q1_max 5 --q2_max 5 --q3_max 5 --q4_max 5
```

You can set the API key via environment variable instead of --api_key:
```
$env:LLM_API_KEY = "YOUR_KEY"  # PowerShell
# or
export LLM_API_KEY=YOUR_KEY      # bash
```

Notes
- The script makes one LLM call per question per student.
- Output JSON is enforced via response_format={"type": "json_object"} and parsed. If parsing fails, raw content or error is stored in feedback cells.
- Scores are clamped between 0 and the provided max for each question.

Troubleshooting
- If you see "openai package is not installed", run "pip install -r requirements.txt".
- Ensure your endpoint is OpenAI-compatible for chat.completions.create.


