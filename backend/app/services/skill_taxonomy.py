"""Fixed Phase H taxonomy. Dependencies point from skill to prerequisite."""
TAXONOMY = [
  [
    "tactics",
    "Тактика",
    [
      [
        "forks",
        "Вилки",
        "Одновременное нападение на несколько целей."
      ],
      [
        "pins",
        "Связки",
        "Использование ограничения подвижности фигуры."
      ],
      [
        "discovered",
        "Вскрытые нападения",
        "Открытие линии атаки другой фигуры."
      ],
      [
        "intermezzo",
        "Промежуточные ходы",
        "Вставка более сильного форсирующего хода вместо ожидаемого ответа."
      ],
      [
        "quiet_combo",
        "Тихие комбинации",
        "Нефорсирующий первый ход с конкретным тактическим продолжением."
      ],
      [
        "mating_nets",
        "Матовые сети и последняя горизонталь",
        "Распознавание и использование матовых угроз."
      ],
      [
        "blunder_avoidance",
        "Защита от висящих фигур",
        "Предотвращение потери незащищённого материала."
      ]
    ]
  ],
  [
    "strategy",
    "Стратегия",
    [
      [
        "pawn_structures",
        "Пешечные структуры",
        "Слабости, проходные и пешечные островки."
      ],
      [
        "weak_squares",
        "Слабые поля и форпосты",
        "Занятие и защита устойчивых опорных полей."
      ],
      [
        "space",
        "Пространство и центр",
        "Контроль ключевых полей и ограничение соперника."
      ],
      [
        "piece_activity",
        "Активность фигур и слонов",
        "Улучшение мобильности и координации фигур."
      ],
      [
        "prophylaxis",
        "Профилактика и угрозы соперника",
        "Распознавание и предотвращение чужих угроз."
      ],
      [
        "positional_exchanges",
        "Позиционные размены",
        "Выбор разменов с учётом структуры и активности."
      ]
    ]
  ],
  [
    "calculation",
    "Расчёт",
    [
      [
        "candidates",
        "Генерация кандидатов",
        "Поиск нескольких обоснованных вариантов."
      ],
      [
        "visualization",
        "Визуализация доски",
        "Удержание позиции после мысленных ходов."
      ],
      [
        "opponent_replies",
        "Предсказание ответов соперника",
        "Учет сильнейших ответов противника."
      ],
      [
        "depth",
        "Глубина расчёта",
        "Расчёт до устойчивой позиции."
      ],
      [
        "leaf_evaluation",
        "Оценка конечной позиции",
        "Сравнение результатов рассчитанных вариантов."
      ]
    ]
  ],
  [
    "endgame",
    "Эндшпиль",
    [
      [
        "basic_mates",
        "Базовые маты",
        "Матование одинокого короля."
      ],
      [
        "pawn",
        "Пешечные окончания",
        "Оппозиция, темпы и превращение."
      ],
      [
        "rook",
        "Ладейные окончания",
        "Активность ладьи и техника типовых позиций."
      ],
      [
        "minor_pieces",
        "Лёгкие фигуры",
        "Окончания со слонами и конями."
      ],
      [
        "conversion_tech",
        "Техника реализации",
        "Доведение устойчивого перевеса до победы."
      ]
    ]
  ],
  [
    "opening",
    "Дебют",
    [
      [
        "repertoire_knowledge",
        "Знание своего репертуара",
        "Воспроизведение изученных вариантов."
      ],
      [
        "development",
        "Развитие и рокировка",
        "Вывод фигур и безопасность короля."
      ],
      [
        "middlegame_plans",
        "Переход в миттельшпиль",
        "Выбор плана из дебютной структуры."
      ]
    ]
  ],
  [
    "practical",
    "Практическая игра",
    [
      [
        "defense_under_pressure",
        "Защита под давлением",
        "Точность решений в сложных позициях."
      ],
      [
        "advantage_conversion",
        "Реализация перевеса",
        "Сохранение преимущества до результата."
      ],
      [
        "time_management",
        "Управление временем",
        "Распределение времени на решения."
      ],
      [
        "resistance",
        "Сопротивление в худших позициях",
        "Сохранение шансов и восстановление позиции."
      ]
    ]
  ]
]
DEPENDENCIES = [
  [
    "tactics.forks",
    "calculation.visualization",
    "Нужно видеть цели после перемещения фигуры."
  ],
  [
    "tactics.pins",
    "calculation.visualization",
    "Связка зависит от геометрии линий."
  ],
  [
    "tactics.discovered",
    "calculation.visualization",
    "Нужно видеть открывающиеся линии."
  ],
  [
    "tactics.intermezzo",
    "calculation.opponent_replies",
    "Промежуточный ход требует проверки ответов."
  ],
  [
    "tactics.intermezzo",
    "calculation.candidates",
    "Нужно искать альтернативу очевидному ответу."
  ],
  [
    "tactics.quiet_combo",
    "calculation.depth",
    "Тихий ход раскрывается в продолжении."
  ],
  [
    "tactics.quiet_combo",
    "calculation.candidates",
    "Тихие кандидаты легко пропустить."
  ],
  [
    "tactics.mating_nets",
    "calculation.visualization",
    "Матовая сеть требует контроля полей бегства."
  ],
  [
    "tactics.blunder_avoidance",
    "calculation.opponent_replies",
    "Перед ходом нужно проверить ответ."
  ],
  [
    "strategy.weak_squares",
    "strategy.pawn_structures",
    "Пешки определяют устойчивость форпостов."
  ],
  [
    "strategy.space",
    "strategy.pawn_structures",
    "Структура определяет доступное пространство."
  ],
  [
    "strategy.piece_activity",
    "strategy.weak_squares",
    "Активность связана с доступными полями."
  ],
  [
    "strategy.prophylaxis",
    "calculation.opponent_replies",
    "Профилактика начинается с чужого замысла."
  ],
  [
    "strategy.positional_exchanges",
    "strategy.piece_activity",
    "Нужно сравнивать активность фигур."
  ],
  [
    "strategy.positional_exchanges",
    "strategy.pawn_structures",
    "Размен меняет структуру."
  ],
  [
    "calculation.opponent_replies",
    "calculation.visualization",
    "Ответы нужно представлять на изменённой доске."
  ],
  [
    "calculation.depth",
    "calculation.visualization",
    "Глубина ограничена точностью представления."
  ],
  [
    "calculation.depth",
    "calculation.opponent_replies",
    "Необходимо учитывать сильные ответы."
  ],
  [
    "calculation.depth",
    "calculation.candidates",
    "Нужно выбрать ветви расчёта."
  ],
  [
    "calculation.leaf_evaluation",
    "strategy.piece_activity",
    "Активность важна для оценки конечной позиции."
  ],
  [
    "calculation.leaf_evaluation",
    "strategy.pawn_structures",
    "Структура влияет на долгосрочную оценку."
  ],
  [
    "endgame.pawn",
    "calculation.depth",
    "Пешечные гонки требуют точного счёта темпов."
  ],
  [
    "endgame.rook",
    "endgame.pawn",
    "Размен ладей может перейти в пешечное окончание."
  ],
  [
    "endgame.minor_pieces",
    "strategy.pawn_structures",
    "Структура определяет силу лёгких фигур."
  ],
  [
    "endgame.conversion_tech",
    "endgame.basic_mates",
    "Нужно уметь завершить выигранное окончание."
  ],
  [
    "endgame.conversion_tech",
    "endgame.pawn",
    "Нужно оценивать переход в пешечный эндшпиль."
  ],
  [
    "opening.middlegame_plans",
    "opening.development",
    "План зависит от готовности фигур."
  ],
  [
    "opening.middlegame_plans",
    "strategy.pawn_structures",
    "Пешечная структура подсказывает план."
  ],
  [
    "practical.defense_under_pressure",
    "strategy.prophylaxis",
    "Нужно видеть и нейтрализовать угрозы."
  ],
  [
    "practical.defense_under_pressure",
    "tactics.blunder_avoidance",
    "Защита требует не терять материал."
  ],
  [
    "practical.advantage_conversion",
    "endgame.conversion_tech",
    "Техника реализации важна для результата."
  ],
  [
    "practical.advantage_conversion",
    "strategy.positional_exchanges",
    "Выигрышные размены снижают риск."
  ],
  [
    "practical.resistance",
    "practical.defense_under_pressure",
    "Точные защитные решения сохраняют шансы."
  ]
]

def seed(conn):
    for i, (category, title, children) in enumerate(TAXONOMY):
        conn.execute("INSERT OR IGNORE INTO skills VALUES(?,?,?,?,?,?)",
                     (category, None, category, title, "Группа навыков: "+title, i))
        for j, (key, name, description) in enumerate(children):
            conn.execute("INSERT OR IGNORE INTO skills VALUES(?,?,?,?,?,?)",
                         (category+"."+key, category, category, name, description, j))
    conn.executemany("INSERT OR IGNORE INTO skill_dependencies(skill_id,depends_on_skill_id,reason_ru) VALUES(?,?,?)", DEPENDENCIES)
