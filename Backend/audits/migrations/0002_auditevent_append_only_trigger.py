from django.db import migrations

CREATE = """
CREATE FUNCTION audits_auditevent_reject_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audits_auditevent is append-only' USING ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER audits_auditevent_append_only
BEFORE UPDATE OR DELETE ON audits_auditevent
FOR EACH ROW EXECUTE FUNCTION audits_auditevent_reject_change();
"""

DROP = """
DROP TRIGGER IF EXISTS audits_auditevent_append_only ON audits_auditevent;
DROP FUNCTION IF EXISTS audits_auditevent_reject_change();
"""


class Migration(migrations.Migration):
    dependencies = [("audits", "0001_initial")]

    operations = [migrations.RunSQL(CREATE, DROP)]
