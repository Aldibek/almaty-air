# Дашборд в Power BI — пошаговая сборка (3 страницы)

Таблицы готовит `src/export_powerbi.py` (он входит в `run_all.sh`) → папка `powerbi/data/`.
Тема в цветах веб-приложения: `powerbi/almaty_air_theme.json`.

> **Mac:** Power BI Desktop работает только на Windows. Варианты: компьютер в университете,
> Windows в Parallels/UTM или веб-версия app.powerbi.com под университетским аккаунтом.
> Эти же таблицы подходят для Tableau Public, который работает на Mac.

## 1. Загрузка
Get data → Text/CSV → все файлы из `powerbi/data/`. В Power Query проверьте типы:
- `date` во всех таблицах → Date (если не распознаётся: Using locale → English (United States));
- `pm25`, погода, `model`, `baseline` → Decimal number;
- `fact_daily[above_who]` → Decimal number (пусто = неизвестно, **не заменять на 0**).

`dim_date` → Table tools → **Mark as date table** (колонка `date`).

## 2. Связи (Model view)
```
dim_date[date]          1 ──< * fact_daily[date]
dim_date[date]          1 ──< * fact_hourly[date]
dim_date[date]          1 ──< * model_predictions[date]
dim_station[station_id] 1 ──< * fact_daily[station_id]
```
Фильтр — single (от измерений к фактам). Остальные таблицы без связей.

## 3. Меры (DAX), New measure в fact_daily
```DAX
Median PM2.5 = MEDIAN ( fact_daily[pm25] )
Days with data = COUNT ( fact_daily[pm25] )
Days above WHO = CALCULATE ( COUNT ( fact_daily[pm25] ), fact_daily[pm25] > 15 )
% Days above WHO = DIVIDE ( [Days above WHO], [Days with data] )
Worst day PM2.5 = MAX ( fact_daily[pm25] )
Worst day date =
    MAXX ( TOPN ( 1, FILTER ( fact_daily, NOT ISBLANK ( fact_daily[pm25] ) ), fact_daily[pm25], DESC ), fact_daily[date] )
% Hours measured = DIVIDE ( SUM ( fact_daily[measured_hours] ), COUNTROWS ( dim_date ) * 24 )
Heating vs off-season =
    DIVIDE ( CALCULATE ( [Median PM2.5], dim_date[heating] = 1 ), CALCULATE ( [Median PM2.5], dim_date[heating] = 0 ) )
PM2.5 30-day avg =
    AVERAGEX ( DATESINPERIOD ( dim_date[date], MAX ( dim_date[date] ), -30, DAY ), CALCULATE ( AVERAGE ( fact_daily[pm25] ) ) )
PM color =
    VAR v = AVERAGE ( fact_daily[pm25] )
    RETURN SWITCH ( TRUE (), ISBLANK ( v ), "#555B66", v <= 15, "#3FB27F", v <= 35, "#E6B84A",
                    v <= 55, "#EC8B3A", v <= 150, "#D9483B", "#8E2C6B" )
Hourly median = MEDIAN ( fact_hourly[pm25] )
MAE model = AVERAGEX ( model_predictions, ABS ( model_predictions[model] - model_predictions[pm25] ) )
MAE baseline = AVERAGEX ( model_predictions, ABS ( model_predictions[baseline] - model_predictions[pm25] ) )
```

## 4. Страницы
Тема: View → Themes → Browse for themes → `almaty_air_theme.json`. Заголовок каждой страницы — **вывод**, а не тема.

**1 · «Smog in Almaty is a heating-season problem»**
- Срезы: `dim_date[year]` (between), `dim_date[heating]`, `dim_date[season]`.
- Карточки: Median PM2.5 · % Days above WHO · Worst day PM2.5 (+ дата) · Heating vs off-season · % Hours measured.
- Line and clustered column chart: ось `dim_date[date]`, столбцы — Average of `pm25` (цвет: Format → Columns → fx → Field value → `PM color`), линия `PM2.5 30-day avg`; Analytics → Constant line = 15 («WHO daily»).
- Matrix «год × месяц»: строки `dim_date[year]`, столбцы `dim_date[month]`, значение `Median PM2.5`, заливка градиентом.

**2 · «Colder days are the smoggy ones»**
- Scatter: X = `fact_daily[temperature]`, Y = `fact_daily[pm25]` (оба Don't summarize), Legend = `dim_date[season]`, **Play axis = `dim_date[year_month]`** (кнопка ▶ проигрывает месяцы). Фильтр страницы: `dim_date[heating] = 1`.
- Второй scatter: X = `mixing_height`.
- Clustered column: `seasons[season]` × `median_pm25`, Tooltips: `coverage` (формат %). Text box: «Хорошо измерены только 2023/24 и 2024/25 — тренд не утверждаем».
- Text box про ветер: сырая корреляция положительная, при прочих равных эффекта нет.

**3 · «Weather predicts smog a bit better than the calendar» + качество данных**
- Line chart: `model_predictions[date]` × `pm25`, `model`, `baseline`; фильтр `fold = test`. Constant line 15.
- Карточки: `MAE model`, `MAE baseline` (фильтр `fold = test`); Text box: «выигрыш ~1 µg/m³, 95% интервал включает 0 — улучшение скромное».
- Bar: `feature_importance[feature]` × `mae_increase`.
- Matrix: `coverage[year]` × `coverage[month]`, значение `share_measured` (%), заливка; Donut: `fact_hourly[flag]` × Count.

## 5. История
- Bookmarks + Page navigator (Insert → Buttons → Navigator).
- Edit interactions: на странице 1 клики по столбцам фильтруют карточки.

## 6. Сдача
File → Save as `almaty_air.pbix` в эту папку + запись экрана 1–2 минуты (демо для Moodle).
