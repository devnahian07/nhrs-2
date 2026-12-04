import 'package:intl/intl.dart';

import 'medical_record.dart';

// ---------------------------------------------------------------------------------------------
// Money helpers (Bangladeshi Taka, 1 Taka = 100 paisa)
// ---------------------------------------------------------------------------------------------

/// The Taka sign used for every amount in the app.
const String kTakaSign = '৳';

final NumberFormat _takaNumber = NumberFormat('#,##0.00', 'en_US');

/// "৳1,250.00" for 125000 paisa. Negative amounts keep their sign in front of the Taka sign.
String formatTaka(int paisa) {
  final sign = paisa < 0 ? '-' : '';
  return '$sign$kTakaSign${_takaNumber.format(paisa.abs() / 100)}';
}

/// Parses a decimal Taka string ("450.00", "12.5", "1,200") into exact paisa, or null when the
/// value is missing or malformed. Avoids floating point so "0.29" stays 29 paisa.
int? parseTakaToPaisa(Object? value) {
  if (value == null) return null;
  if (value is int) return value * 100;
  if (value is num) return (value * 100).round();
  final text = value.toString().trim().replaceAll(',', '');
  final match = RegExp(r'^(-?)(\d*)(?:\.(\d*))?$').firstMatch(text);
  if (match == null) return null;
  final whole = match.group(2) ?? '';
  final fraction = match.group(3) ?? '';
  if (whole.isEmpty && fraction.isEmpty) return null;
  final wholePaisa = (int.tryParse(whole.isEmpty ? '0' : whole) ?? 0) * 100;
  final padded = '${fraction}00'.substring(0, 2);
  var paisa = wholePaisa + (int.tryParse(padded) ?? 0);
  // Round half up on the third decimal, if any.
  if (fraction.length > 2 && (int.tryParse(fraction[2]) ?? 0) >= 5) paisa += 1;
  return match.group(1) == '-' ? -paisa : paisa;
}

extension _MoneyReader on Map<String, dynamic> {
  /// Exact paisa from `<key>_paisa`, falling back to the decimal `<key>` string, then 0.
  int readPaisa(String key) => readIntOrNull('${key}_paisa') ?? parseTakaToPaisa(this[key]) ?? 0;
}

// ---------------------------------------------------------------------------------------------
// Vocabularies shared with the server
// ---------------------------------------------------------------------------------------------

const Map<String, String> kBillStatusLabels = {
  'unpaid': 'Unpaid',
  'paid': 'Paid',
};

const Map<String, String> kPaymentMethodLabels = {
  'cash': 'Cash',
  'card': 'Card',
  'mobile_banking': 'Mobile Banking',
};

const Map<String, String> kProductCategoryLabels = {
  'medicine': 'Medicine',
  'surgical': 'Surgical',
  'medical_device': 'Medical Device',
  'personal_care': 'Personal Care',
  'other': 'Other',
};

// ---------------------------------------------------------------------------------------------
// Models
// ---------------------------------------------------------------------------------------------

/// One line of a pharmacy bill (a product handed over at the counter).
class PharmacyBillItem {
  final int id;
  final int? productId;
  final String productName;
  final String category;
  final String categoryLabel;
  final String? unit;
  final int unitPricePaisa;
  final int quantity;
  final int lineTotalPaisa;
  final int? prescriptionItemId;
  final String? prescribedMedicine;
  final int? prescriptionRecordId;

  const PharmacyBillItem({
    required this.id,
    required this.productName,
    required this.category,
    required this.categoryLabel,
    required this.unitPricePaisa,
    required this.quantity,
    required this.lineTotalPaisa,
    this.productId,
    this.unit,
    this.prescriptionItemId,
    this.prescribedMedicine,
    this.prescriptionRecordId,
  });

  factory PharmacyBillItem.fromJson(Map<String, dynamic> json) {
    final category = json.readNonEmptyString('category') ?? 'other';
    final quantity = json.readInt('quantity', fallback: 1);
    final unitPrice = json.readPaisa('unit_price');
    final lineTotal = json.readIntOrNull('line_total_paisa') ?? parseTakaToPaisa(json['line_total']);
    return PharmacyBillItem(
      id: json.readInt('id'),
      productId: json.readIntOrNull('product_id'),
      productName: json.readNonEmptyString('product_name') ?? 'Item',
      category: category,
      categoryLabel: json.readNonEmptyString('category_label') ?? kProductCategoryLabels[category] ?? humanizeCode(category),
      unit: json.readNonEmptyString('unit'),
      unitPricePaisa: unitPrice,
      quantity: quantity,
      lineTotalPaisa: lineTotal ?? unitPrice * quantity,
      prescriptionItemId: json.readIntOrNull('prescription_item_id'),
      prescribedMedicine: json.readNonEmptyString('prescribed_medicine'),
      prescriptionRecordId: json.readIntOrNull('prescription_record_id'),
    );
  }

  bool get isPrescribed => prescriptionItemId != null || prescribedMedicine != null;

  /// "3 strip x ৳12.00" (or "3 x ৳12.00" without a unit).
  String get quantityLabel {
    final unitLabel = unit;
    return unitLabel == null
        ? '$quantity x ${formatTaka(unitPricePaisa)}'
        : '$quantity $unitLabel x ${formatTaka(unitPricePaisa)}';
  }
}

/// A bill created by a pharmacist when medicines or other items are handed to the patient
/// (PharmacyBillResponse). Bills are paid at the pharmacy counter.
class PharmacyBill {
  final int id;
  final String billNumber;
  final int? pharmacyId;
  final String pharmacyName;
  final String? pharmacyAddress;
  final String? pharmacyPhone;
  final String? pharmacistName;
  final int subtotalPaisa;
  final int discountPaisa;
  final int totalPaisa;
  final String status;
  final String statusLabel;
  final String? paymentMethod;
  final String? paymentMethodLabel;
  final String? note;
  final DateTime? createdAt;
  final DateTime? paidAt;
  final List<PharmacyBillItem> items;

  const PharmacyBill({
    required this.id,
    required this.billNumber,
    required this.pharmacyName,
    required this.subtotalPaisa,
    required this.discountPaisa,
    required this.totalPaisa,
    required this.status,
    required this.statusLabel,
    this.pharmacyId,
    this.pharmacyAddress,
    this.pharmacyPhone,
    this.pharmacistName,
    this.paymentMethod,
    this.paymentMethodLabel,
    this.note,
    this.createdAt,
    this.paidAt,
    this.items = const <PharmacyBillItem>[],
  });

  factory PharmacyBill.fromJson(Map<String, dynamic> json) {
    final id = json.readInt('id');
    final status = (json.readNonEmptyString('status') ?? 'unpaid').toLowerCase();
    final items = json.readObjectList('items', PharmacyBillItem.fromJson);
    final itemsSubtotal = items.fold<int>(0, (sum, item) => sum + item.lineTotalPaisa);
    final subtotal = json.readIntOrNull('subtotal_paisa') ?? parseTakaToPaisa(json['subtotal']) ?? itemsSubtotal;
    final discount = json.readPaisa('discount');
    final total = json.readIntOrNull('total_paisa') ?? parseTakaToPaisa(json['total']) ?? (subtotal - discount);
    final paymentMethod = json.readNonEmptyString('payment_method');
    return PharmacyBill(
      id: id,
      billNumber: json.readNonEmptyString('bill_number') ?? 'Bill #$id',
      pharmacyId: json.readIntOrNull('pharmacy_id'),
      pharmacyName: json.readNonEmptyString('pharmacy_name') ?? 'Pharmacy',
      pharmacyAddress: json.readNonEmptyString('pharmacy_address'),
      pharmacyPhone: json.readNonEmptyString('pharmacy_phone'),
      pharmacistName: json.readNonEmptyString('pharmacist_name'),
      subtotalPaisa: subtotal,
      discountPaisa: discount,
      totalPaisa: total,
      status: status,
      statusLabel: json.readNonEmptyString('status_label') ?? kBillStatusLabels[status] ?? humanizeCode(status),
      paymentMethod: paymentMethod,
      paymentMethodLabel: json.readNonEmptyString('payment_method_label') ??
          (paymentMethod == null ? null : kPaymentMethodLabels[paymentMethod] ?? humanizeCode(paymentMethod)),
      note: json.readNonEmptyString('note'),
      createdAt: json.readDateTime('created_at'),
      paidAt: json.readDateTime('paid_at'),
      items: items,
    );
  }

  bool get isPaid => status == 'paid';

  bool get hasDiscount => discountPaisa != 0;

  int get itemCount => items.length;

  /// "3 items" / "1 item".
  String get itemCountLabel => itemCount == 1 ? '1 item' : '$itemCount items';

  String get totalLabel => formatTaka(totalPaisa);
}
