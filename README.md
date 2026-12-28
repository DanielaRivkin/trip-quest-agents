# The Trip Quest: צוות סוכנים שמתכנן טיול קבוצתי

**מה בנינו:** צוות של ארבעה סוכנים. סוכן הנסיעות מנהל שלושה מומחים: תקציב ויעדים, מתכנן המסלול ונציג המטיילים. הם מציעים, פוסלים ומתקנים עד 3 סבבים, וכשאין פתרון הם פונים לנועה עם חלופות ושאלה.

**כלי ומודל:** Claude Code (subagents) עם Claude Sonnet 5.6, וסקריפטים ב-Python לחישובים, לבדיקת כללים ולניהול הסבבים.

**איך מריצים:** פותחים את תיקיית הריפו ב-Claude Code וכותבים `Use the travel-agent to plan scenario s1`. התוכנית והיומן נשמרים ב-`your_solution/outputs/`. לא צריך מפתח API. פרטים ב-[`your_solution/yourProjectCode/README.md`](your_solution/yourProjectCode/README.md).

**איפה מה:** שלבים 1 עד 4 ב-`your_solution/stage1-single-agent` עד `stage4-travel-agent`, התוצרים ב-`your_solution/outputs`, והקוד ב-`your_solution/yourProjectCode`. השוואה בין הסוכן היחיד לצוות: [`your_solution/before-after.md`](your_solution/before-after.md). שלוש הרצות של כל תרחיש: [`your_solution/stability`](your_solution/stability/README.md).

**עמוד קריא לנועה:** [`your_solution/trip-page/index.html`](your_solution/trip-page/index.html) מראה את ארבע התוצאות. מורידים את הקובץ ופותחים בדפדפן.

![עמוד התוכנית לנועה: טבלה שמראה מי משתתף בכל פעילות](your_solution/trip-page/preview.png)

חומרי האתגר ב-`instructions_and_data/` הם קניינה של Place IL.
