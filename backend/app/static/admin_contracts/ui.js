import { FINDINGS, FINDINGS_BY, KEEP_LIST } from "./lib/recommendations.js";
import { escapeHtml } from "./render.js?v=20261118-15";
import { formatDateTime } from "./lib/format.js";
import { SCHEMA_SQL } from "./lib/api.js";
import { normalizeContractData } from "./lib/defaults.js";

const LEVELS = { critical: "Критично", important: "Важно", advice: "Имеет смысл" };

function vehicleAssignmentFields(data) {
  const normalized = normalizeContractData(data);
  const rows = normalized.vehicles || [];
  const blocks = rows
    .map((row, index) => {
      const remove =
        rows.length > 1
          ? `<button type="button" class="ghost vehicle-remove" data-action="vehicle-remove" data-index="${index}">Удалить</button>`
          : "";
      return `
        <div class="vehicle-row wide" data-vehicle-index="${index}">
          <div class="vehicle-row-head">
            <span>Вариант ${index + 1}</span>
            ${remove}
          </div>
          <div class="form-grid">
            <label class="field"><span class="field-label">Марка</span>
              <input data-vehicle-index="${index}" data-vehicle-field="make" type="text" value="${escapeHtml(row.make)}" placeholder="Volkswagen" />
            </label>
            <label class="field"><span class="field-label">Модель</span>
              <input data-vehicle-index="${index}" data-vehicle-field="model" type="text" value="${escapeHtml(row.model)}" placeholder="Polo" />
            </label>
            <label class="field"><span class="field-label">Год от</span>
              <input data-vehicle-index="${index}" data-vehicle-field="yearFrom" type="text" value="${escapeHtml(row.yearFrom)}" placeholder="2016" />
            </label>
            <label class="field"><span class="field-label">Год до</span>
              <input data-vehicle-index="${index}" data-vehicle-field="yearTo" type="text" value="${escapeHtml(row.yearTo)}" placeholder="2020" />
            </label>
          </div>
        </div>`;
    })
    .join("");
  return `
    ${blocks}
    <div class="wide vehicle-add-wrap">
      <button type="button" class="ghost" data-action="vehicle-add">+ Добавить марку / модель</button>
    </div>`;
}

function field(label, name, data, extra = {}) {
  const value = data[name] ?? "";
  const wide = extra.wide ? " wide" : "";
  const hint = extra.hint ? `<span class="field-hint">${escapeHtml(extra.hint)}</span>` : "";
  let control;
  if (extra.type === "select") {
    control = `<select name="${name}">${extra.options
      .map(([v, t]) => `<option value="${escapeHtml(v)}" ${String(value) === v ? "selected" : ""}>${escapeHtml(t)}</option>`)
      .join("")}</select>`;
  } else if (extra.type === "textarea") {
    control = `<textarea name="${name}" rows="${extra.rows || 3}">${escapeHtml(value)}</textarea>`;
  } else {
    control = `<input name="${name}" type="${extra.type || "text"}" value="${escapeHtml(value)}" placeholder="${escapeHtml(extra.placeholder || "")}" />`;
  }
  return `<label class="field${wide}"><span class="field-label">${escapeHtml(label)}</span>${control}${hint}</label>`;
}

function section(title, inner) {
  return `<section class="form-section"><h3>${escapeHtml(title)}</h3><div class="form-grid">${inner}</div></section>`;
}

function renderCarInvoiceForm(data) {
  const buyerFields =
    data.clientType === "legal"
      ? [
          field("Организация", "clientCompany", data, { wide: true }),
          field("УНП", "clientUnp", data),
          field("Адрес", "clientAddress", data, { wide: true }),
          field("Телефон", "clientPhone", data),
        ]
      : [
          field("ФИО", "clientName", data, { wide: true }),
          field("Адрес", "clientAddress", data, { wide: true }),
          field("Паспорт", "passport", data),
          field("Идентификационный номер", "personalNumber", data),
          field("Телефон", "clientPhone", data),
        ];
  return `
    <form class="form" id="contract-form">
      ${section(
        "Счёт на оплату авто",
        [
          field("Номер счёта", "invoiceNumber", data),
          field("Дата счёта", "invoiceDate", data, { type: "date" }),
          field("Марка", "invoiceCarMake", data, { placeholder: data.vehicleMake || "Mitsubishi" }),
          field("Модель", "invoiceCarModel", data, { placeholder: data.vehicleModel || "Outlander" }),
          field("Год выпуска", "invoiceCarYear", data, { placeholder: "2014" }),
          field("VIN", "invoiceCarVin", data, { placeholder: data.vehicleVin || "Z8T…" }),
          field("Сумма за авто, BYN", "invoiceAmount", data, { placeholder: "30888,00" }),
          field("НДС", "vatMode", data, {
            type: "select",
            options: [
              ["none", "Не исчисляется"],
              ["included20", "20 % включён в сумму"],
              ["onTop20", "20 % сверх суммы"],
            ],
          }),
        ].join(""),
      )}
      ${section(
        "Покупатель",
        [
          field("Тип", "clientType", data, {
            type: "select",
            options: [
              ["individual", "Физическое лицо"],
              ["legal", "Юридическое лицо"],
            ],
          }),
          ...buyerFields,
        ].join(""),
      )}
      <p class="hint">Этот счёт не входит в пакет договора — только отдельный документ на оплату автомобиля.</p>
    </form>`;
}

function renderSaleForm(data) {
  const buyer =
    data.clientType === "legal"
      ? [
          field("Наименование", "clientCompany", data, { wide: true }),
          field("УНП", "clientUnp", data),
          field("Адрес", "clientAddress", data, { wide: true }),
          field("Руководитель", "clientDirector", data),
          field("Руководитель (родительный)", "clientDirectorGenitive", data),
          field("Основание", "clientBasis", data),
        ]
      : [
          field("Пол", "gender", data, {
            type: "select",
            options: [
              ["male", "Мужской"],
              ["female", "Женский"],
            ],
          }),
          field("ФИО", "clientName", data, { wide: true, placeholder: "Иванов Иван Иванович" }),
          field("Идентификационный номер", "personalNumber", data),
          field("Паспорт", "passport", data, { placeholder: "MC3886924" }),
          field("Кем выдан", "passportIssuer", data),
          field("Дата выдачи", "passportDate", data, { type: "date" }),
          field("Адрес", "clientAddress", data, { wide: true }),
        ];
  return `
    <form class="form" id="contract-form">
      ${section(
        "Договор",
        [
          field("Название документа", "documentTitle", data, { wide: true, placeholder: "ДКП, Пежо 308" }),
          field("Тип договора", "packageType", data, {
            type: "select",
            options: [
              ["by", "Беларусь — поиск и подбор"],
              ["eu", "ЕС — аукционы и доставка"],
              ["dkp", "ДКП — купля-продажа"],
            ],
          }),
          field("Номер", "contractNumber", data, { placeholder: "001-0226" }),
          field("Дата", "contractDate", data, { type: "date" }),
          field("Город", "city", data),
        ].join(""),
      )}
      <p class="hint">Продавец — ООО «Сканди Моторс». Текст как в договоре NV300: цена, оплата на счёт Сканди и акт приёма-передачи приложением № 1.</p>
      ${section(
        "Покупатель",
        [
          field("Тип", "clientType", data, {
            type: "select",
            options: [
              ["individual", "Физическое лицо"],
              ["legal", "Юридическое лицо"],
            ],
          }),
          ...buyer,
          field("Телефон", "clientPhone", data),
        ].join(""),
      )}
      ${section(
        "Транспортное средство",
        [
          field("Марка", "invoiceCarMake", data, { placeholder: "Nissan" }),
          field("Модель", "invoiceCarModel", data, { placeholder: "NV300" }),
          field("Год выпуска", "invoiceCarYear", data, { placeholder: "2016" }),
          field("Цвет", "saleColor", data, { placeholder: "серый" }),
          field("Регистрационный знак", "salePlate", data, { placeholder: "2IAT0247" }),
          field("VIN", "invoiceCarVin", data, { wide: true }),
          field("Свидетельство о регистрации", "saleRegDoc", data, {
            wide: true,
            placeholder: "серия 2ТМ № 0046730 выдано 23.01.2026г.",
          }),
          field("Как назвать в акте", "saleKind", data, {
            wide: true,
            placeholder: "Легковой автомобиль (вагон)",
          }),
        ].join(""),
      )}
      ${section(
        "Цена",
        [
          field("Стоимость, BYN", "amount", data, { placeholder: "57000" }),
          field("Дата акта приема-передачи", "actDate", data, { type: "date" }),
        ].join(""),
      )}
      <details class="executor-details">
        <summary>Реквизиты продавца — Сканди Моторс</summary>
        <div class="form-grid">
          ${field("Полное наименование", "executorName", data, { wide: true })}
          ${field("УНП", "executorUnp", data)}
          ${field("Адрес", "executorAddress", data, { wide: true })}
          ${field("Директор", "executorDirector", data)}
          ${field("Директор в родительном", "executorDirectorGenitive", data)}
          ${field("Подпись", "executorDirectorShort", data)}
        </div>
      </details>
    </form>`;
}

export function renderForm(data, { tab = "contract" } = {}) {
  if (tab === "invoice") return renderCarInvoiceForm(data);
  if (data.packageType === "dkp") return renderSaleForm(data);
  const clientFields =
    data.clientType === "legal"
      ? [
          field("Наименование", "clientCompany", data, { wide: true, placeholder: "ООО «...»" }),
          field("УНП", "clientUnp", data),
          field("Юридический адрес", "clientAddress", data, { wide: true }),
          field("Директор (именительный)", "clientDirector", data),
          field("Директор (родительный)", "clientDirectorGenitive", data, { hint: "в лице директора …" }),
          field("Основание полномочий", "clientBasis", data),
          field("Банковские реквизиты", "clientBankDetails", data, { wide: true }),
        ]
      : [
          field("Пол (для формулировок)", "gender", data, {
            type: "select",
            options: [
              ["male", "Мужской"],
              ["female", "Женский"],
            ],
          }),
          field("ФИО полностью", "clientName", data, { wide: true, hint: "Как в паспорте", placeholder: "Иванов Иван Иванович" }),
          field("Адрес регистрации", "clientAddress", data, { wide: true }),
          field("Паспорт", "passport", data, { placeholder: "BM1234567" }),
          field("Кем выдан", "passportIssuer", data),
          field("Дата выдачи", "passportDate", data, { type: "date" }),
          field("Идентификационный номер", "personalNumber", data),
        ];

  const by = (data.packageType || "by") !== "eu";
  const assignment = by
    ? [
        vehicleAssignmentFields(data),
        field("Пробег не более", "mileageMax", data, { placeholder: "150000", hint: "В километрах. Число меньше 1000 считается тысячами." }),
        field("Двигатель", "engineSpec", data, { placeholder: "1.2 бензин, 1.5 дизель" }),
        field("КПП", "transmission", data, { placeholder: "автомат" }),
        field("Цвет", "color", data, { placeholder: "не белый" }),
        field("Максимальная цена ТС", "vehicleBudget", data, { placeholder: "25000" }),
        field("Валюта цены ТС", "vehicleBudgetCurrency", data, {
          type: "select",
          options: ["BYN", "USD", "EUR"].map((c) => [c, c]),
        }),
        field("VIN / конкретный лот", "vehicleVin", data, { placeholder: "если уже указан" }),
        field("Где ищем", "marketplace", data, { wide: true }),
        field("Иные пожелания", "vehicleNotes", data, {
          wide: true,
          placeholder: "один владелец, без окраса, зимняя резина",
        }),
      ]
    : [
        field("Марка", "vehicleMake", data, { placeholder: "Volkswagen" }),
        field("Модель", "vehicleModel", data, { placeholder: "Golf" }),
        field("Год от", "vehicleYearFrom", data, { placeholder: "2018" }),
        field("Год до", "vehicleYearTo", data, { placeholder: "2022" }),
        field("Максимальная цена лота", "vehicleBudget", data, { placeholder: "8500" }),
        field("Валюта лота", "vehicleBudgetCurrency", data, {
          type: "select",
          options: ["EUR", "USD", "BYN", "PLN"].map((c) => [c, c]),
        }),
        field("Площадки", "marketplace", data, { wide: true }),
        field("Иные пожелания", "vehicleNotes", data, { wide: true, placeholder: "без окраса, автомат, до 150 тыс. км" }),
      ];

  const moneyFields = [
    field("Вознаграждение, BYN", "amount", data),
    field("НДС", "vatMode", data, {
      type: "select",
      options: [
        ["none", "Не исчисляется"],
        ["included20", "20 % включён в сумму"],
        ["onTop20", "20 % сверх суммы"],
      ],
    }),
    field("Срок оплаты счёта, раб. дней", "prepaidDays", data),
    field("Срок на подпись акта, раб. дней", "actReviewDays", data),
    field("Возврат при отказе, раб. дней", "refundDays", data),
  ];
  if (!by) {
    moneyFields.push(
      field("Оплата инвойса за лот, банк. дней", "invoicePayDays", data, { hint: "Критично для аукциона" }),
      field("Ответ по ставке до (Минск)", "bidReplyTime", data),
      field("Неустойка за невыкуп, %", "penaltyPercent", data),
    );
  }

  return `
    <form class="form" id="contract-form">
      ${section(
        "Пакет документов",
        [
          field("Название документа", "documentTitle", data, {
            wide: true,
            placeholder: "Пежо 308, Дедкова",
          }),
          field("Тип договора", "packageType", data, {
            type: "select",
            options: [
              ["by", "Беларусь — поиск и подбор"],
              ["eu", "ЕС — аукционы и доставка"],
              ["dkp", "ДКП — купля-продажа"],
            ],
          }),
          field("Номер договора", "contractNumber", data, { placeholder: by ? "Б191026" : "П100926" }),
          field("Дата договора", "contractDate", data, { type: "date" }),
          field("Город", "city", data),
        ].join(""),
      )}
      ${section(
        "Заказчик",
        [
          field("Тип", "clientType", data, {
            type: "select",
            options: [
              ["individual", "Физическое лицо"],
              ["legal", "Юридическое лицо"],
            ],
          }),
          ...clientFields,
          field("Телефон", "clientPhone", data, { placeholder: "+375 (29) 000-00-00" }),
          field("Email", "clientEmail", data),
          field("Мессенджер", "clientMessenger", data),
        ].join(""),
      )}
      ${section("Задание на подбор", assignment.join(""))}
      ${section(
        "Стоимость и сроки",
        [
          ...moneyFields,
          `<label class="check wide"><input type="checkbox" name="photoConsent" ${data.photoConsent ? "checked" : ""} /><span>Клиент согласен на публикацию фото подобранного авто (без VIN и ФИО)</span></label>`,
        ].join(""),
      )}
      ${section(
        "Счёт на оплату услуг подбора",
        [
          field("Номер счёта", "invoiceNumber", data, {
            placeholder: `01-${(data.invoiceDate || data.contractDate || "").slice(8, 10) || "дд"}${(data.invoiceDate || data.contractDate || "").slice(5, 7) || "мм"}гг`,
            hint: "В пакете договора — счёт за услуги. Сумма берётся из стоимости услуг выше.",
          }),
          field("Дата счёта", "invoiceDate", data, { type: "date" }),
        ].join(""),
      )}
      ${section(
        "Акт оказанных услуг",
        [
          field("Номер акта", "actNumber", data, { hint: "Пусто = номер договора + «-А»", placeholder: `${data.contractNumber || "Б…"}-А` }),
          field("Дата акта", "actDate", data, { type: "date" }),
          field("Период услуг с", "serviceFrom", data, { type: "date" }),
          field("Период услуг по", "serviceTo", data, { type: "date" }),
          field("Формулировка услуги (счёт и акт)", "serviceDescription", data, { type: "textarea", wide: true }),
        ].join(""),
      )}
      <details class="executor-details">
        <summary>Реквизиты Исполнителя</summary>
        <div class="form-grid">
          ${field("Полное наименование", "executorName", data, { wide: true })}
          ${field("Краткое", "executorShort", data)}
          ${field("УНП", "executorUnp", data)}
          ${field("Адрес", "executorAddress", data, { wide: true })}
          ${field("Директор", "executorDirector", data)}
          ${field("Директор в родительном", "executorDirectorGenitive", data)}
          ${field("Подпись (инициалы)", "executorDirectorShort", data)}
          ${field("Телефон", "executorPhone", data)}
          ${field("Email", "executorEmail", data)}
          ${field("Расчётный счёт", "executorAccount", data)}
          ${field("Банк", "executorBank", data, { wide: true })}
        </div>
      </details>
    </form>`;
}

export function renderAnalysis() {
  const findings = FINDINGS.map(
    (item, i) => `
      <li class="finding finding-${item.level}">
        <div class="finding-head">
          <span class="finding-num">${String(i + 1).padStart(2, "0")}</span>
          <span class="pill pill-${item.level}">${LEVELS[item.level]}</span>
          <h3>${escapeHtml(item.title)}</h3>
        </div>
        <dl>
          <div><dt>Как было</dt><dd>${escapeHtml(item.was)}</dd></div>
          <div><dt>Риск</dt><dd>${escapeHtml(item.risk)}</dd></div>
          <div><dt>Как в шаблоне</dt><dd>${escapeHtml(item.fix)}</dd></div>
        </dl>
      </li>`,
  ).join("");

  return `
    <div class="analysis">
      <header class="analysis-hero">
        <p class="eyebrow">Разбор образца · Корж / XL / подбор ЕС</p>
        <h2>Что в текущем договоре ломается и что мы поправили</h2>
        <p>Образец рабочий как коммерческий щит: «мы не продавцы автомобиля». Юридически он смешанный, с дырами в сроках, учёте и потребительском праве. Ниже — конкретные правки, уже заложенные в новый шаблон.</p>
      </header>
      <section class="keep">
        <h3>Что оставляем</h3>
        <ul>${KEEP_LIST.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul>
      </section>
      <ol class="findings">${findings}</ol>
      <header class="analysis-hero" style="margin-top:40px">
        <p class="eyebrow">Разбор интернет-образца · подбор в Беларуси</p>
        <h2>Почему шаблон «Автогуд» нельзя брать как есть</h2>
        <p>Это чужой договор 2024 года про поиск в ЕС и лизинговые аукционы, с водяным знаком autogood.by. Для подбора на рынке РБ он и по рынку не тот, и по ответственности опасный.</p>
      </header>
      <ol class="findings">
        ${FINDINGS_BY.map(
          (item, i) => `
      <li class="finding finding-${item.level}">
        <div class="finding-head">
          <span class="finding-num">${String(i + 1).padStart(2, "0")}</span>
          <span class="pill pill-${item.level}">${LEVELS[item.level]}</span>
          <h3>${escapeHtml(item.title)}</h3>
        </div>
        <dl>
          <div><dt>Как в образце</dt><dd>${escapeHtml(item.was)}</dd></div>
          <div><dt>Риск</dt><dd>${escapeHtml(item.risk)}</dd></div>
          <div><dt>Как в шаблоне РБ</dt><dd>${escapeHtml(item.fix)}</dd></div>
        </dl>
      </li>`,
        ).join("")}
      </ol>
      <aside class="disclaimer">Шаблон подготовлен как рабочий проект документов ООО «Сканди Моторс» под законодательство Республики Беларусь. Перед массовым использованием его стоит показать вашему юристу и бухгалтеру: режим НДС, учётная политика и фактическая схема расчётов с площадками могут требовать точечной подстройки. Счёт выставляется за услугу подбора, а не за сам автомобиль — иначе вы становитесь продавцом ТС.</aside>
    </div>`;
}

export function renderLogin({ error = "", mode = "signin" } = {}) {
  const isSignup = mode === "signup";
  return `
    <div class="gate-card">
      <p class="eyebrow">Scandi Motors</p>
      <h1>${isSignup ? "Создать вход" : "Вход в архив"}</h1>
      <p class="gate-lead">Один адрес для вас и коллеги. Договоры лежат в облаке и открываются с любого компьютера.</p>
      <form data-form="${isSignup ? "signup" : "signin"}" class="gate-form">
        <label class="field wide"><span class="field-label">Email</span><input name="email" type="email" autocomplete="username" required /></label>
        <label class="field wide"><span class="field-label">Пароль</span><input name="password" type="password" autocomplete="${isSignup ? "new-password" : "current-password"}" minlength="6" required /></label>
        ${error ? `<p class="gate-error">${escapeHtml(error)}</p>` : ""}
        <button type="submit" class="primary gate-submit">${isSignup ? "Создать учётную запись" : "Войти"}</button>
      </form>
      <button type="button" class="text-btn" data-action="${isSignup ? "show-signin" : "show-signup"}">
        ${isSignup ? "Уже есть вход — войти" : "Первый раз — создать учётную запись"}
      </button>
    </div>`;
}

export function renderSetup({ error = "", url = "", anonKey = "" } = {}) {
  return `
    <div class="gate-card gate-card-wide">
      <p class="eyebrow">Подключение облака · один раз</p>
      <h1>Сделать архив общим</h1>
      <ol class="setup-steps">
        <li>Откройте <a href="https://supabase.com" target="_blank" rel="noreferrer">supabase.com</a>, создайте бесплатный проект. Регион лучше взять в ЕС (Frankfurt или Ireland).</li>
        <li>Authentication → Providers → Email: выключите <b>Confirm email</b>, сохраните.</li>
        <li>SQL Editor → New query → вставьте скрипт ниже → Run.</li>
        <li>Project Settings → API: скопируйте Project URL и anon public key.</li>
      </ol>
      <label class="field wide"><span class="field-label">SQL для облака</span>
        <textarea id="schema-sql" rows="8" readonly>${escapeHtml(SCHEMA_SQL)}</textarea>
      </label>
      <button type="button" class="ghost" data-action="copy-sql">Скопировать SQL</button>
      <form data-form="setup" class="gate-form">
        <label class="field wide"><span class="field-label">Project URL</span><input name="url" value="${escapeHtml(url)}" placeholder="https://xxxxx.supabase.co" required /></label>
        <label class="field wide"><span class="field-label">anon public key</span><textarea name="anonKey" rows="3" required placeholder="eyJhbGciOi...">${escapeHtml(anonKey)}</textarea></label>
        ${error ? `<p class="gate-error">${escapeHtml(error)}</p>` : ""}
        <button type="submit" class="primary gate-submit">Подключить облако</button>
      </form>
      <button type="button" class="text-btn" data-action="skip-cloud">Пока работать без облака</button>
      <p class="gate-note">Не копируйте service_role key — только anon public. После двух учёток в Authentication выключите «Allow new users to sign up», чтобы посторонние не регистрировались.</p>
    </div>`;
}

function packageLabel(row) {
  const type = row?.payload?.packageType;
  if (type === "eu") return "ЕС";
  if (type === "dkp") return "ДКП";
  return "Беларусь";
}

export function renderArchive({ rows = [], query = "", error = "", showNew = false } = {}) {
  const filtered = rows.filter((row) => {
    const q = query.trim().toLowerCase();
    if (!q) return true;
    const title = row?.payload?.documentTitle || "";
    return `${title} ${row.contract_number || ""} ${row.client_name || ""} ${packageLabel(row)}`.toLowerCase().includes(q);
  });
  const body = filtered.length
    ? filtered
        .map(
          (row) => `
        <tr data-action="open" data-id="${escapeHtml(row.id)}">
          <td>${escapeHtml(row?.payload?.documentTitle || "Без названия")}</td>
          <td>${escapeHtml(packageLabel(row))}</td>
          <td>${escapeHtml(row.contract_number || "—")}</td>
          <td>${escapeHtml(row.client_name || "Без клиента")}</td>
          <td>${escapeHtml(formatDateTime(row.updated_at))}</td>
          <td class="archive-actions">
            <button type="button" data-action="delete" data-id="${escapeHtml(row.id)}">Удалить</button>
          </td>
        </tr>`,
        )
        .join("")
    : `<tr><td colspan="6" class="archive-empty">${
        rows.length ? "Ничего не найдено." : "Документов пока нет. Создайте первый — он останется в этом списке."
      }</td></tr>`;

  return `
    <div class="archive">
      ${
        showNew
          ? `<form class="new-doc" id="new-doc-form">
              <h2>Новый документ</h2>
              <label class="field wide"><span class="field-label">Название</span>
                <input name="title" required placeholder="Например: Пежо 308, Дедкова" autofocus />
              </label>
              <fieldset class="new-doc-types">
                <legend>Тип договора</legend>
                <label><input type="radio" name="packageType" value="by" checked /> Беларусь — поиск и подбор</label>
                <label><input type="radio" name="packageType" value="eu" /> ЕС — аукционы и доставка</label>
                <label><input type="radio" name="packageType" value="dkp" /> ДКП</label>
              </fieldset>
              <div class="new-doc-actions">
                <button type="submit" class="primary">Создать и открыть</button>
                <button type="button" class="ghost" data-action="cancel-new">Отмена</button>
              </div>
            </form>`
          : ""
      }
      <div class="archive-bar">
        <input name="search" value="${escapeHtml(query)}" placeholder="Поиск по названию, клиенту или номеру" data-action="search" />
        <button type="button" class="primary" data-action="new">Новый документ</button>
      </div>
      ${error ? `<p class="gate-error">${escapeHtml(error)}</p>` : ""}
      <table class="archive-table">
        <thead>
          <tr>
            <th>Название</th>
            <th>Тип</th>
            <th>Номер</th>
            <th>Клиент</th>
            <th>Изменён</th>
            <th></th>
          </tr>
        </thead>
        <tbody>${body}</tbody>
      </table>
    </div>`;
}
