import argparse
import json
import os
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
from tenacity import retry, stop_after_attempt, wait_exponential

try:
    from openai import OpenAI
except ImportError:
    OpenAI = None  # type: ignore


# Persian column headers in the input Excel
LAST_NAME_COL = "نام خانوادگی"
FIRST_NAME_COL = "نام"
USERNAME_COL = "نام کاربری"
ANSWER_COLS = [
    "پاسخ 1",
    "پاسخ 2",
    "پاسخ 3",
    "پاسخ 4",
]
SCORE_COLS = [
    "نمره پاسخ 1",
    "نمره پاسخ 2",
    "نمره پاسخ 3",
    "نمره پاسخ 4",
]

# Feedback columns we will add to the output
FEEDBACK_COLS = [
    "بازخورد پاسخ 1",
    "بازخورد پاسخ 2",
    "بازخورد پاسخ 3",
    "بازخورد پاسخ 4",
]


@dataclass
class QuestionConfig:
    title_q1: str
    title_q2: str
    title_q3: str
    title_q4: str
    max_q1: float
    max_q2: float
    max_q3: float
    max_q4: float

    @property
    def titles(self) -> List[str]:
        return [self.title_q1, self.title_q2, self.title_q3, self.title_q4]

    @property
    def maxima(self) -> List[float]:
        return [self.max_q1, self.max_q2, self.max_q3, self.max_q4]


def build_client(base_url: str, api_key: str) -> Any:
    if OpenAI is None:
        raise RuntimeError(
            "openai package is not installed. Please run: pip install -r requirements.txt"
        )
    return OpenAI(base_url=base_url, api_key=api_key)


def build_prompt(question_title: str, answer_text: str, max_points: float) -> List[Dict[str, str]]:
    system_instructions = (
        "You are a strict but fair TA. Grade the student's answer for the given question title. "
        "Return a concise JSON object with 'score' (numeric, 0 to max_points) and 'feedback' (short critique)."
    )
    user_prompt = (
        f"Question Title: {question_title}\n\n"
        f"Max Points: {max_points}\n\n"
        f"Student Answer:\n{answer_text if (answer_text and str(answer_text).strip()) else '[No answer provided]'}\n\n"
        "Rules:\n"
        "- Score only the content relevant to the question title.\n"
        "- Be consistent and objective.\n"
        "- Feedback should be actionable and at most 2 sentences.\n"
        "- Output strictly valid JSON with keys: score, feedback. No extra text."
    )
    return [
        {"role": "system", "content": system_instructions},
        {"role": "user", "content": user_prompt},
    ]


def parse_json_response(text: str) -> Tuple[Optional[float], Optional[str]]:
    try:
        data = json.loads(text)
        score = data.get("score")
        feedback = data.get("feedback")
        if isinstance(score, (int, float)) and (isinstance(feedback, str) or feedback is None):
            return float(score), feedback
    except Exception:
        pass
    return None, None


@retry(wait=wait_exponential(multiplier=1, min=1, max=8), stop=stop_after_attempt(3))
def grade_with_llm(
    client: Any,
    model: str,
    question_title: str,
    answer_text: str,
    max_points: float,
) -> Tuple[Optional[float], Optional[str], Optional[str]]:
    messages = build_prompt(question_title, answer_text, max_points)

    try:
        completion = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=0.2,
            response_format={"type": "json_object"},
        )
        content = completion.choices[0].message.content or ""
        score, feedback = parse_json_response(content)
        return score, feedback, content
    except Exception as e:
        return None, None, f"ERROR: {e}"


def clamp(value: Optional[float], min_value: float, max_value: float) -> Optional[float]:
    if value is None:
        return None
    try:
        v = float(value)
        if v < min_value:
            return min_value
        if v > max_value:
            return max_value
        return v
    except Exception:
        return None


def process_excel(
    input_path: str,
    output_path: str,
    client: Any,
    model: str,
    qcfg: QuestionConfig,
) -> None:
    df = pd.read_excel(input_path)

    # Ensure required columns exist
    required_cols = [LAST_NAME_COL, FIRST_NAME_COL, USERNAME_COL] + ANSWER_COLS
    for col in required_cols:
        if col not in df.columns:
            raise ValueError(f"Missing required column in Excel: {col}")

    # Prepare feedback columns
    for fcol in FEEDBACK_COLS:
        if fcol not in df.columns:
            df[fcol] = None

    # Ensure score columns exist (create if missing)
    for scol in SCORE_COLS:
        if scol not in df.columns:
            df[scol] = None

    for row_idx in range(len(df)):
        for q_index in range(4):
            answer_col = ANSWER_COLS[q_index]
            score_col = SCORE_COLS[q_index]
            feedback_col = FEEDBACK_COLS[q_index]

            answer_val = df.at[row_idx, answer_col]
            max_points = qcfg.maxima[q_index]
            title = qcfg.titles[q_index]

            score, feedback, raw = grade_with_llm(
                client=client,
                model=model,
                question_title=title,
                answer_text=str(answer_val) if not pd.isna(answer_val) else "",
                max_points=max_points,
            )

            clamped_score = clamp(score, 0, max_points)

            df.at[row_idx, score_col] = clamped_score
            df.at[row_idx, feedback_col] = feedback if feedback is not None else raw

    # Write out
    df.to_excel(output_path, index=False)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Evaluate student answers in an Excel file using an LLM (one call per question per student)."
        )
    )
    parser.add_argument("--input", required=True, help="Path to input Excel (xlsx)")
    parser.add_argument(
        "--output",
        required=False,
        default="graded_output.xlsx",
        help="Path to output Excel (xlsx)",
    )
    parser.add_argument(
        "--base_url",
        required=False,
        help="Custom API base URL for the LLM-compatible endpoint",
        default="https://api.avalapis.ir/v1",

    )
    parser.add_argument(
        "--model",
        required=False,
        default="gpt-5-mini",
        help="Model name to use",
    )
    parser.add_argument(
        "--api_key",
        required=False,
        default=os.getenv("LLM_API_KEY", ""),
        help="API key for the endpoint (or set env LLM_API_KEY)",
    )

    # Question titles
    parser.add_argument("--q1_title", required=False, help="Title for Question 1")
    parser.add_argument("--q2_title", required=False, help="Title for Question 2")
    parser.add_argument("--q3_title", required=False, help="Title for Question 3")
    parser.add_argument("--q4_title", required=False, help="Title for Question 4")

    # Max points per question
    parser.add_argument("--q1_max", type=float, default=5.0, help="Max points for Q1")
    parser.add_argument("--q2_max", type=float, default=5.0, help="Max points for Q2")
    parser.add_argument("--q3_max", type=float, default=5.0, help="Max points for Q3")
    parser.add_argument("--q4_max", type=float, default=5.0, help="Max points for Q4")

    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if not args.api_key:
        raise SystemExit(
            "Missing API key. Provide --api_key or set environment variable LLM_API_KEY."
        )

    client = build_client(base_url=args.base_url, api_key=args.api_key)

    qcfg = QuestionConfig(
        title_q1="از دیدگاه شما، در ده سال آینده چگونه این حوزه می‌تواند بر سیاست‌گذاری‌های عمومی تأثیر بگذارد؟ یک سناریوی آینده‌نگرانه طراحی کنید که در آن مدل‌های محاسباتی به بهبود تصمیم‌گیری اجتماعی کمک می‌کنند.", #args.q1_title,
        title_q2="چالش‌های احتمالی در مسیر این تحول چیست و چگونه می‌توان بر آن غلبه کرد؟", #args.q2_title,
        title_q3="یک مشکل اجتماعی را که به نظر شما مهم است انتخاب کنید (مثلاً فقر، نابرابری جنسیتی، انتشار اخبار جعلی و ...) و توضیح دهید که چرا این مسئله به راه‌حل محاسباتی نیاز دارد.", #args.q3_title,
        title_q4="یک سیستم یا ابزار محاسباتی طراحی کنید که بتواند این مشکل را کاهش دهد. این ابزار چگونه کار می‌کند؟ چه نوع داده‌هایی را پردازش می‌کند؟ چه خروجی‌ای ارائه می‌دهد؟", #args.q4_title,
        max_q1=args.q1_max,
        max_q2=args.q2_max,
        max_q3=args.q3_max,
        max_q4=args.q4_max,
    )

    process_excel(
        input_path=args.input,
        output_path=args.output,
        client=client,
        model=args.model,
        qcfg=qcfg,
    )

    print(f"Done. Wrote graded results to: {args.output}")


if __name__ == "__main__":
    main()


