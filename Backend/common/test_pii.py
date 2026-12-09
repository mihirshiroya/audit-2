from common.pii import mask_account, mask_email, mask_name, mask_record, mask_text, mask_value


def test_account_keeps_last_four():
    assert mask_account("544657797542") == "XXXXXXXX7542"
    assert mask_account("12") == "XX"


def test_name_keeps_initials():
    assert mask_name("Aryan Maharaj") == "A*** M***"


def test_email_keeps_domain():
    assert mask_email("aryan.maharaj@apex-mfg.example") == "a***@apex-mfg.example"


def test_free_text_identifiers_are_scrubbed():
    text = "Paid to 544657797542 IFSC SBIN0225221 GSTIN 24AKRYL6545K2Z1 PAN AKRYL6545K mail a@b.com call 9876543210"
    masked = mask_text(text)
    for secret in ("544657797542", "SBIN0225221", "24AKRYL6545K2Z1", "AKRYL6545K", "a@b.com", "9876543210"):
        assert secret not in masked
    assert "XXXXXXXX7542" in masked


def test_amounts_and_codes_are_left_alone():
    assert mask_text("Invoice INV-000123 for 53544.00 INR") == "Invoice INV-000123 for 53544.00 INR"


def test_field_registry_and_nested_records():
    record = {
        "vendor": {"name": "Konda PLC", "address": "H.No. 969, Tank Ganj", "gstin": "24AKRYL6545K2Z1"},
        "payments": [{"bank_account": "331910954731", "amount": 18491}],
        "description": "Refund to 717046749726",
    }
    masked = mask_record(record)
    assert masked["vendor"] == {"name": "K*** P***", "address": "[address]", "gstin": "[gstin]"}
    assert masked["payments"][0] == {"bank_account": "XXXXXXXX4731", "amount": 18491}
    assert masked["description"] == "Refund to XXXXXXXX9726"
    assert record["vendor"]["name"] == "Konda PLC"
    assert mask_value("name", None) is None
