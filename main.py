import os
import json
from datetime import datetime
import requests
import pandas as pd
from dotenv import load_dotenv

# --- КОНСТАНТЫ ---
API_URL = "https://seller-analytics-api.wildberries.ru/api/v2/search-report/report"


# --- ФУНКЦИИ ДЛЯ ПОЛУЧЕНИЯ ДАННЫХ ОТ ПОЛЬЗОВАТЕЛЯ ---

def get_user_input(prompt, required=True, input_type=str, validator=None):
    """Универсальная функция для получения и валидации ввода пользователя."""
    while True:
        user_input = input(prompt)
        if not user_input and required:
            print("Ошибка: это поле обязательно для заполнения.")
            continue
        if not user_input and not required:
            return None
        try:
            value = input_type(user_input)
            if validator and not validator(value):
                continue
            return value
        except ValueError:
            print(f"Ошибка: неверный формат. Ожидается тип {input_type.__name__}.")


def get_list_input(prompt, item_type=int):
    """Получает список значений, разделенных запятыми."""
    user_input = input(prompt)
    if not user_input:
        return []
    try:
        return [item_type(item.strip()) for item in user_input.split(',')]
    except ValueError:
        print(f"Ошибка: одно из значений не соответствует типу {item_type.__name__}. Попробуйте снова.")
        return get_list_input(prompt, item_type)


def get_boolean_input(prompt, default=True):
    """Получает булево значение (Да/Нет)."""
    val = input(f"{prompt} [Y/n]: ").lower()
    if val == 'n' or val == 'no':
        return False
    return True


def get_request_params():
    """Собирает все необходимые параметры для запроса к API у пользователя."""
    print("Пожалуйста, введите параметры для запроса отчета.\n")

    print("--- Текущий период (обязательно) ---")
    current_period_start = get_user_input("Дата начала (YYYY-MM-DD): ")
    current_period_end = get_user_input("Дата окончания (YYYY-MM-DD): ")

    print("\n--- Прошлый период для сравнения (опционально) ---")
    past_period_start = get_user_input("Дата начала (YYYY-MM-DD): ", required=False)
    past_period_end = get_user_input("Дата окончания (YYYY-MM-DD): ", required=False)

    print("\n--- Фильтры (опционально, введите через запятую) ---")
    nmIds = get_list_input("Список артикулов WB (nmId): ", item_type=int)
    subjectIds = get_list_input("Список ID предметов (subjectId): ", item_type=int)
    brandNames = get_list_input("Список брендов: ", item_type=str)
    tagIds = get_list_input("Список ID тегов: ", item_type=int)

    print("\n--- Позиция товаров (обязательно) ---")
    position_clusters = ["all", "firstHundred", "secondHundred", "below"]
    positionCluster = get_user_input(
        f"Товары с какой средней позицией показывать ({', '.join(position_clusters)}): ",
        validator=lambda x: x in position_clusters
    )

    print("\n--- Сортировка (обязательно) ---")
    order_by_fields = ["avgPosition", "openCard", "addToCart", "openToCart", "orders", "cartToOrder", "visibility",
                       "minPrice", "maxPrice"]
    order_by_field = get_user_input(
        f"Поле для сортировки ({', '.join(order_by_fields)}): ",
        validator=lambda x: x in order_by_fields
    )
    order_by_modes = ["asc", "desc"]
    order_by_mode = get_user_input(
        f"Порядок сортировки ({', '.join(order_by_modes)}): ",
        validator=lambda x: x in order_by_modes
    )

    print("\n--- Дополнительные параметры ---")
    while True:
        includeSubstitutedSKUs = get_boolean_input("Показать данные по запросам с подменным артикулом?", default=True)
        includeSearchTexts = get_boolean_input("Показать данные по поисковым запросам без учёта подменного артикула?",
                                               default=True)
        if includeSubstitutedSKUs or includeSearchTexts:
            break
        print("Ошибка: includeSubstitutedSKUs и includeSearchTexts не могут одновременно быть False.")

    print("\n--- Пагинация (обязательно) ---")
    limit = get_user_input("Количество групп в ответе (<= 1000): ", input_type=int, validator=lambda x: x <= 1000)
    offset = get_user_input("Сдвиг (offset): ", input_type=int)

    # Формирование словаря payload
    payload = {
        "currentPeriod": {
            "start": current_period_start,
            "end": current_period_end
        },
        "positionCluster": positionCluster,
        "orderBy": {
            "field": order_by_field,
            "mode": order_by_mode
        },
        "limit": limit,
        "offset": offset
    }

    if past_period_start and past_period_end:
        payload["pastPeriod"] = {"start": past_period_start, "end": past_period_end}
    if nmIds: payload["nmIds"] = nmIds
    if subjectIds: payload["subjectIds"] = subjectIds
    if brandNames: payload["brandNames"] = brandNames
    if tagIds: payload["tagIds"] = tagIds

    # Добавляем булевы параметры только если они не равны значению по-умолчанию
    if not includeSubstitutedSKUs: payload["includeSubstitutedSKUs"] = False
    if not includeSearchTexts: payload["includeSearchTexts"] = False

    return payload


# --- ФУНКЦИЯ ДЛЯ ВЫПОЛНЕНИЯ ЗАПРОСА ---

def fetch_report(token, payload):
    """Отправляет POST-запрос к API и возвращает JSON-ответ."""
    headers = {
        'Authorization': token,
        'Content-Type': 'application/json'
    }
    try:
        print("\nОтправка запроса к API Wildberries...")
        response = requests.post(API_URL, headers=headers, data=json.dumps(payload))
        response.raise_for_status()  # Вызовет исключение для 4xx/5xx ответов
        print("Ответ успешно получен.")
        return response.json()
    except requests.exceptions.RequestException as e:
        print(f"Ошибка при выполнении запроса: {e}")
        if 'response' in locals() and response.content:
            print("Текст ответа сервера:", response.text)
        return None


# --- ФУНКЦИИ ДЛЯ ОБРАБОТКИ И СОХРАНЕНИЯ ДАННЫХ ---

def flatten_metric(data_dict, prefix):
    """Преобразует метрику вида {'current': X, 'dynamics': Y} в плоский словарь."""
    flat = {}
    if data_dict:
        flat[(prefix, 'Текущее')] = data_dict.get('current')
        flat[(prefix, 'Динамика, %')] = data_dict.get('dynamics')
    return flat


def process_and_save_to_excel(data):
    """Обрабатывает JSON-ответ и сохраняет его в Excel-файл с несколькими листами."""
    if not data or 'data' not in data:
        print("Ошибка: получен пустой или некорректный ответ от API.")
        return

    report_data = data['data']

    # Генерируем уникальное имя файла с временной меткой
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"wb_search_report_{timestamp}.xlsx"

    with pd.ExcelWriter(filename, engine='openpyxl') as writer:
        # --- Лист 1: Общая информация ---
        print("Формирование листа 'Общая информация'...")
        common_info = []
        info = report_data.get('commonInfo', {})
        pos_info = report_data.get('positionInfo', {})
        vis_info = report_data.get('visibilityInfo', {})

        common_info.extend([
            {'Группа': 'Рейтинг продавца', 'Параметр': 'Текущий рейтинг',
             'Значение': info.get('supplierRating', {}).get('current'),
             'Динамика, %': info.get('supplierRating', {}).get('dynamics')},
            {'Группа': 'Товары в рекламе', 'Параметр': 'Количество',
             'Значение': info.get('advertisedProducts', {}).get('current'),
             'Динамика, %': info.get('advertisedProducts', {}).get('dynamics')},
            {'Группа': 'Всего товаров', 'Параметр': 'Количество', 'Значение': info.get('totalProducts'),
             'Динамика, %': None},
            {'Группа': 'Средняя позиция', 'Параметр': 'Среднее значение',
             'Значение': pos_info.get('average', {}).get('current'),
             'Динамика, %': pos_info.get('average', {}).get('dynamics')},
            {'Группа': 'Средняя позиция', 'Параметр': 'Медианное значение',
             'Значение': pos_info.get('median', {}).get('current'),
             'Динамика, %': pos_info.get('median', {}).get('dynamics')},
            {'Группа': 'Видимость', 'Параметр': 'Видимость, %',
             'Значение': vis_info.get('visibility', {}).get('current'),
             'Динамика, %': vis_info.get('visibility', {}).get('dynamics')},
            {'Группа': 'Видимость', 'Параметр': 'Переходы в карточку',
             'Значение': vis_info.get('openCard', {}).get('current'),
             'Динамика, %': vis_info.get('openCard', {}).get('dynamics')},
        ])
        pd.DataFrame(common_info).to_excel(writer, sheet_name='Общая информация', index=False)

        # --- Лист 2: Детализация по товарам (основная таблица) ---
        print("Формирование листа 'Детализация по товарам'...")
        all_items = []
        for group in report_data.get('groups', []):
            for item in group.get('items', []):
                flat_item = {
                    ('Общее', 'ID группы (предмет)'): group.get('subjectId'),
                    ('Общее', 'Название группы (предмет)'): group.get('subjectName'),
                    ('Товар', 'Артикул WB'): item.get('nmId'),
                    ('Товар', 'Название'): item.get('name'),
                    ('Товар', 'Артикул продавца'): item.get('vendorCode'),
                    ('Товар', 'Бренд'): item.get('brandName'),
                    ('Товар', 'В рекламе'): 'Да' if item.get('isAdvertised') else 'Нет',
                    ('Товар', 'Подменный артикул'): 'Да' if item.get('isSubstitutedSKU') else 'Нет',
                    ('Рейтинг', 'Есть рейтинг'): 'Да' if item.get('isCardRated') else 'Нет',
                    ('Рейтинг', 'Общий'): item.get('rating'),
                    ('Рейтинг', 'По отзывам'): item.get('feedbackRating'),
                    ('Цена', 'Мин. цена'): item.get('price', {}).get('minPrice'),
                    ('Цена', 'Макс. цена'): item.get('price', {}).get('maxPrice'),
                    ('Товар', 'URL фото'): item.get('mainPhoto'),
                }

                # Добавляем все метрики
                flat_item.update(flatten_metric(item.get('avgPosition'), 'Средняя позиция'))
                flat_item.update(flatten_metric(item.get('openCard'), 'Переходы в карточку'))
                flat_item.update(flatten_metric(item.get('addToCart'), 'Добавления в корзину'))
                flat_item.update(flatten_metric(item.get('openToCart'), 'Конверсия в корзину, %'))
                flat_item.update(flatten_metric(item.get('orders'), 'Заказы'))
                flat_item.update(flatten_metric(item.get('cartToOrder'), 'Конверсия в заказ, %'))
                flat_item.update(flatten_metric(item.get('visibility'), 'Видимость, %'))

                all_items.append(flat_item)

        if all_items:
            df_items = pd.DataFrame(all_items)
            df_items.columns = pd.MultiIndex.from_tuples(df_items.columns)
            # ----- ИЗМЕНЕНИЕ ЗДЕСЬ -----
            # Убрали index=False, чтобы избежать NotImplementedError
            # Теперь будет записан индекс строк, но зато сохранятся двухуровневые заголовки.
            df_items.to_excel(writer, sheet_name='Детализация по товарам')
        else:
            print("Предупреждение: не найдено товаров для детализации.")

        # --- Листы с данными для графиков ---
        chart_data_map = {
            'График позиций (по дням)': report_data.get('positionInfo', {}).get('chartItems', []),
            'Видимость (по дням)': report_data.get('visibilityInfo', {}).get('byDay', []),
            'Видимость (по неделям)': report_data.get('visibilityInfo', {}).get('byWeek', []),
            'Видимость (по месяцам)': report_data.get('visibilityInfo', {}).get('byMonth', []),
        }

        for sheet_name, chart_data in chart_data_map.items():
            if chart_data:
                print(f"Формирование листа '{sheet_name}'...")
                df_chart = pd.DataFrame(chart_data)
                # Переименовываем столбцы на русский
                df_chart.rename(columns={
                    'dt': 'Дата',
                    'average': 'Средняя позиция',
                    'median': 'Медианная позиция',
                    'visibility': 'Видимость, %',
                    'open': 'Переходы в карточку'
                }, inplace=True)
                df_chart.to_excel(writer, sheet_name=sheet_name, index=False)

    print(f"\nОтчет успешно сохранен в файл: {filename}")


# --- ОСНОВНАЯ ФУНКЦИЯ ---

def main():
    """Главная функция скрипта."""
    load_dotenv()
    api_token = os.getenv("WB_API_TOKEN")

    if not api_token:
        print("Ошибка: не найден WB_API_TOKEN в файле .env или переменных окружения.")
        return

    params = get_request_params()
    report_data = fetch_report(api_token, params)

    if report_data:
        process_and_save_to_excel(report_data)


if __name__ == "__main__":
    main()