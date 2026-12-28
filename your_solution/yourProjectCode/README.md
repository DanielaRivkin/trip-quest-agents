# קוד הפרויקט

## איך מריצים
1. צריך גרסה עדכנית של Claude Code, מחוברת לחשבון, ו-Python 3. אין ספריות להתקין ואין מפתחות.
2. פותחים את תיקיית הריפו הראשית ב-Claude Code, כדי שהסוכנים שב-`.claude/agents` ייטענו.
3. כותבים: `Use the travel-agent to plan scenario s1` (או `s2` עד `s7`), ומאשרים לו להריץ את `desk.py`.
4. התוצאה נשמרת ב-`your_solution/outputs/trip_plan_s1.json` וב-`trace_s1.json`. התוצאות של `s5` עד `s7`, התרחישים שכתבנו בעצמנו, נשמרות ב-[`new-scenarios/`](../new-scenarios/README.md). הרצה חדשה של אותו תרחיש מחליפה את התוצאה הקודמת.
5. בדיקה: `python instructions_and_data/selfValidationTool/validate.py`. ב-Mac ייתכן שצריך `python3` במקום `python`.

## מה יש כאן
<div dir="rtl">

| מה | תפקיד |
|---|---|
| `agents/` | עותק של הוראות הסוכנים. Claude Code מריץ את הקבצים שב-`.claude/agents` |
| `tools/desk.py` | השולחן של סוכן הנסיעות: סדר העבודה, 3 הסבבים, היומן וכתיבת התוצרים |
| `tools/compare_destinations.py` | מחשב כמה עולה כל יעד ומכין חבילות של תחבורה ומלון |
| `tools/handoff.py` | מכין את הקלט של מתכנן המסלול ומרכיב את התוכנית המלאה |
| `tools/check_plan.py` | בודק כללים, סכומים, חזרות, מי נשאר לבד בפעילות או בערב ולמי אין מה לעשות לפני הערב, בעזרת הבודק של האתגר |
| `tools/compare_stages.py` | משווה את הסוכן היחיד של שלב 1 לצוות, באותן מדידות |
| `tools/make_page.py`, `tools/page_template.html` | בונים את העמוד לנועה, `your_solution/trip-page/index.html`, מתוך קובצי התוצרים. אחרי הרצה חדשה צריך להריץ שוב |
| `tools/compare_runs.py` | משווה בין שלוש ההרצות של כל תרחיש |
| `tests/test_rounds.py` | 13 בדיקות בלי AI: מה קורה אחרי 3 סבבים, לאן חוזרת פסילה, חדרים, ערבים וימים ריקים, מה חלופה משחררת, ושהתוצאות נוצרות מהתשובות השמורות |
| `runs/<תרחיש>/` | כל ההודעות של ההרצה, קלט ותשובה לכל סוכן, לפי הסדר |

</div>
