import { dash, formatDateInvoice, formatDateShort, initialsFromFullName, parseIsoDate, todayIso } from "./format.js";
import { moneyPhrase } from "./money.js";

function priceClause(amount) {
  const phrase = moneyPhrase(amount || "0");
  return /копе/i.test(phrase) ? phrase : `${phrase} ноль копеек`;
}

function buyerGender(d) {
  if (d.clientType === "legal") return { who: "именуемое", reg: "расположенное" };
  if (d.gender === "female") return { who: "именуемая", reg: "зарегистрированная" };
  return { who: "именуемый", reg: "зарегистрированный" };
}

function buyerIntro(d) {
  const g = buyerGender(d);
  if (d.clientType === "legal") {
    return `${dash(d.clientCompany, "________________")}, ${g.reg} по адресу: ${dash(d.clientAddress, "________________")}, УНП ${dash(d.clientUnp, "________________")}, в лице ${dash(d.clientDirectorGenitive, "________________")}, действующего на основании ${dash(d.clientBasis, "Устава")}, ${g.who} далее «Покупатель»`;
  }
  const issued = d.passportDate ? `${formatDateShort(d.passportDate)}г.` : "__________";
  return `${dash(d.clientName, "________________")}, ${g.reg} по адресу: ${dash(d.clientAddress, "________________")}, паспорт ${dash(d.passport, "________________")} выдан ${issued} ${dash(d.passportIssuer, "________________")}, ID ${dash(d.personalNumber, "________________")}, ${g.who} далее «Покупатель»`;
}

function sellerIntro(d) {
  return `${dash(d.executorName, "Общество с ограниченной ответственностью «Сканди Моторс»")}, расположенное по адресу ${dash(d.executorAddress, "Республика Беларусь, г. Минск, ул. Скрыганова, дом 6, помещение 7")}, УНП ${dash(d.executorUnp, "193866357")}, именуемое далее «Продавец», в лице директора ${dash(d.executorDirectorGenitive, "Герасимца Максима Сергеевича")}, действующего на основании Устава`;
}

function vehicleFacts(d) {
  const name = [d.invoiceCarMake, d.invoiceCarModel].filter(Boolean).join(" ") || "________________";
  return {
    name,
    year: dash(d.invoiceCarYear, "________"),
    plate: dash(d.salePlate, "________________"),
    color: dash(d.saleColor, "________________"),
    vin: dash(d.invoiceCarVin, "________________"),
    reg: dash(d.saleRegDoc, "серия ______ № ________ выдано __________"),
    kind: dash(d.saleKind, "Легковой автомобиль (вагон)"),
  };
}

function paymentClause(d) {
  return `Оплата транспортного средства производится Покупателем Продавцу в белорусских рублях, в безналичной форме, путём перечисления денежных средств в размере полной стоимости транспортного средства на расчётный счёт Продавца ${dash(d.executorAccount, "BY58 ALFA 3012 2G91 3900 1027 0000")} в ${dash(d.executorBank, "ЗАО «АЛЬФА-БАНК», 220013, г. Минск, ул. Сурганова, 43-47")}. СВИФТ - ${dash(d.executorSwift, "ALFABY2X")}, УНП ${dash(d.executorBankUnp, "101541947")}, ОКПО ${dash(d.executorOkpo, "37526626")}, в день подписания сторонами настоящего договора. Дополнительные условия могут быть определены дополнительным соглашением.`;
}

function signs(d) {
  const buyerName = d.clientType === "legal" ? dash(d.clientCompany) : dash(d.clientName, "________________");
  const buyerShort =
    d.clientType === "legal"
      ? initialsFromFullName(d.clientDirector) || "________________"
      : initialsFromFullName(d.clientName) || "________________";
  return {
    leftTitle: "Продавец:",
    rightTitle: "Покупатель:",
    leftLines: [dash(d.executorShort, "ООО «Сканди Моторс»")],
    rightLines: [buyerName],
    leftRole: "Директор",
    rightRole: "",
    leftSign: `_____________ ${dash(d.executorDirectorShort, "Герасимец М.С.")}`,
    rightSign: `___________________ ${buyerShort}`,
  };
}

/** Sale contract in the form of the signed Scandi Motors NV300 agreement. */
export function buildSaleContract(d) {
  const number = dash(d.contractNumber, "________");
  const place = `Республика Беларусь, г. ${dash(d.city, "Минск")}`;
  const date = formatDateInvoice(d.contractDate);
  const car = vehicleFacts(d);
  return {
    kind: "sale",
    title: "Договор купли-продажи механического транспортного средства",
    subtitle: ["(прицепа к нему, или самоходной машины)", `№ ${number}`],
    meta: { city: place, date },
    preamble: `${sellerIntro(d)}, с одной стороны, и ${buyerIntro(d)}, с другой стороны, заключили настоящий договор о нижеследующем:`,
    blocks: [
      {
        type: "p",
        text: "1. Продавец, осуществляющий торговлю транспортными средствами в порядке, установленном действующим законодательством Республики Беларусь и Уставом предприятия, продает Покупателю транспортное средство:",
      },
      {
        type: "p",
        text: `Марка, модель: ${car.name}; год выпуска: ${car.year}; регистрационный знак (транзитный номер): ${car.plate}, цвет: ${car.color}; идентификационный номер (номер кузова, шасси, рамы, заводской, серийный): ${car.vin}; серия и номер свидетельства о регистрации транспортного средства: ${car.reg}.`,
      },
      { type: "p", text: `2. Стоимость транспортного средства составляет ${priceClause(d.amount)}.` },
      { type: "p", text: `3. ${paymentClause(d)}` },
      {
        type: "p",
        text: "4. Права, обязанности и ответственность сторон по договору определяются законодательством Республики Беларусь.",
      },
      {
        type: "p",
        text: "5. Продавец гарантирует, что на момент заключения договора отсутствуют ограничения (обременения) и запреты на совершение сделок с транспортным средством, указанным в договоре, транспортное средство никому не подарено, не продано, не заложено, не передано в аренду, на него не наложен арест, судебного спора о нем не имеется, свободно от любых прав и притязаний со стороны третьих лиц.",
      },
      {
        type: "p",
        text: "6. Для передачи транспортного средства оформляется акт приёма-передачи (Приложение № 1 к Договору), подтверждающий факт перехода права собственности на транспортное средство от Продавца к Покупателю.",
      },
      {
        type: "p",
        text: "7. Все споры и разногласия, возникшие между сторонами по настоящему договору или в связи с ним, разрешаются в порядке, установленном действующим законодательством Республики Беларусь.",
      },
      {
        type: "p",
        text: "8. Настоящий договор составлен в двух экземплярах, имеющих одинаковую юридическую силу, по одному для каждой из сторон.",
      },
      { type: "heading", text: "9. Подписи сторон:" },
    ],
    signatures: signs(d),
  };
}

/** Appendix 1: buyer handover act, same text as «акт приема покупателем». */
export function buildTransferAct(d) {
  const number = dash(d.contractNumber, "________");
  const contractDate = formatDateInvoice(d.contractDate);
  const actDate = formatDateInvoice(d.actDate || d.contractDate).replace(/г\.$/, " г.");
  const car = vehicleFacts(d);
  const g = buyerGender(d);
  const buyerName = d.clientType === "legal" ? dash(d.clientCompany) : dash(d.clientName, "________________");
  const buyerShort =
    d.clientType === "legal"
      ? initialsFromFullName(d.clientDirector) || "________________"
      : initialsFromFullName(d.clientName) || "________________";
  const buyerPassport =
    d.clientType === "legal"
      ? `УНП ${dash(d.clientUnp, "________________")}`
      : `Паспорт ${dash(d.passport, "________________")} выдан ${d.passportDate ? `${formatDateShort(d.passportDate)}г.` : "__________"} ${dash(d.passportIssuer, "________________")}.`;
  const address = dash(d.executorAddress, "г. Минск, ул. Скрыганова, дом 6, помещение 7.");
  const buyerAddress = dash(d.clientAddress, "________________");
  const buyerAddressLine =
    buyerAddress === "________________" || buyerAddress.endsWith(".") ? buyerAddress : `${buyerAddress}.`;
  return {
    kind: "transfer",
    kicker: "Приложение №1",
    title: "АКТ ПРИЕМА-ПЕРЕДАЧИ АВТОМОБИЛЯ",
    subtitle: [`к Договору купли-продажи № ${number} от ${contractDate}`],
    meta: { city: `г. ${dash(d.city, "Минск")}`, date: actDate },
    preamble: `${dash(d.executorShort, "ООО «Сканди Моторс»")} именуемое в дальнейшем «Продавец», в лице директора ${dash(d.executorDirectorGenitive, "Герасимца Максима Сергеевича")}, действующего на основании Устава, и ${buyerName}, ${g.who} в дальнейшем «Покупатель», с другой стороны, при совместном наименовании «Стороны», заключили между собой настоящий акт приёма-передачи к договору купли-продажи № ${number} от ${contractDate} о нижеследующем:`,
    blocks: [
      {
        type: "p",
        text: `Продавец передал, а покупатель принял ${car.kind} ${car.name}, ${car.year} г. в., цвет ${car.color}, VIN: ${car.vin}.`,
      },
      {
        type: "p",
        text: `Стоимость переданного транспортного средства составляет ${priceClause(d.amount)}, без НДС.`,
      },
      {
        type: "p",
        text: "Покупатель произвел внешний осмотр транспортного средства и не имеет претензий к транспортному средству.",
      },
      {
        type: "p",
        text: "Настоящий акт приёма-передачи составлен в 3 (трех) экземплярах, имеющих равную юридическую силу.",
      },
      { type: "p", text: "Адреса сторон и их иные реквизиты:" },
      { type: "space" },
      { type: "p", text: "Продавец:" },
      { type: "space" },
      { type: "p", text: dash(d.executorShort, "ООО «Сканди Моторс»") },
      { type: "p", text: `УНП:${dash(d.executorUnp, "193866357")}` },
      { type: "p", text: address.endsWith(".") ? address : `${address}.` },
      { type: "p", text: dash(d.executorEmail, "scandimotorsby@gmail.com") },
      { type: "p", text: `Тел: ${dash(d.executorPhone, "+375336987799")}` },
      { type: "space" },
      { type: "p", text: "Банковские реквизиты:" },
      { type: "p", text: `Р/c ${dash(d.executorAccount, "BY58 ALFA 3012 2G91 3900 1027 0000")} в BYN` },
      { type: "p", text: "ЗАО «АЛЬФА-БАНК»." },
      { type: "p", text: "220013 Минск, ул. Сурганова, 43-47." },
      {
        type: "p",
        text: `СВИФТ - ${dash(d.executorSwift, "ALFABY2X")}, УНП ${dash(d.executorBankUnp, "101541947")}, ОКПО ${dash(d.executorOkpo, "37526626")}.`,
      },
      { type: "space" },
      { type: "p", text: "Покупатель:" },
      { type: "space" },
      { type: "p", text: buyerName },
      { type: "p", text: buyerAddressLine },
      { type: "p", text: buyerPassport },
      ...(d.clientType === "legal" ? [] : [{ type: "p", text: `ID ${dash(d.personalNumber, "________________")}` }]),
      { type: "space" },
      { type: "p", text: `__________________________/ ${dash(d.executorDirectorShort, "Герасимец М.С.")}` },
      { type: "p", text: `_____________________ / ${buyerShort}` },
    ],
    signatures: null,
  };
}

export function suggestSaleNumber(iso) {
  const p = parseIsoDate(iso) || parseIsoDate(todayIso());
  return `001-${String(p.m).padStart(2, "0")}${String(p.y).slice(2)}`;
}
