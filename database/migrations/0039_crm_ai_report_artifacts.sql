-- M16: the unshipped local 0037 used the same DDL. Keep its files and ledger entry.
DO $migration$
DECLARE
    legacy boolean := false;
    spec record;
    rel regclass;
    cols text[];
    rules text[];
BEGIN
    IF to_regclass(format('%I.schema_migrations', current_schema())) IS NOT NULL THEN
        SELECT EXISTS (SELECT FROM schema_migrations WHERE version='0037_crm_ai_report_artifacts.sql')
            INTO legacy;
    END IF;
    IF NOT legacy THEN
        CREATE TABLE crm_ai_saved_reports (
            id uuid PRIMARY KEY,
            conversation_record_id uuid NOT NULL REFERENCES crm_ai_conversation_records(id) ON DELETE CASCADE,
            snapshot_digest bytea NOT NULL CHECK (octet_length(snapshot_digest) = 32),
            generation_revision text NOT NULL CHECK (btrim(generation_revision) <> ''),
            report_title text NOT NULL CHECK (btrim(report_title) <> ''),
            report_payload jsonb NOT NULL CHECK (jsonb_typeof(report_payload) = 'object'),
            required_permissions text[] NOT NULL,
            required_actions text[] NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (conversation_record_id, snapshot_digest)
        );
        CREATE INDEX crm_ai_saved_reports_record_time_idx
            ON crm_ai_saved_reports(conversation_record_id, created_at DESC, id DESC);

        CREATE TABLE crm_ai_saved_report_files (
            report_id uuid NOT NULL REFERENCES crm_ai_saved_reports(id) ON DELETE CASCADE,
            format varchar(4) NOT NULL CHECK (format IN ('pdf', 'docx', 'json')),
            filename text NOT NULL CHECK (btrim(filename) <> ''),
            content bytea NOT NULL CHECK (octet_length(content) > 0),
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (report_id, format)
        );
        RETURN;
    END IF;

    -- Only adopt the two tables when the recorded legacy installation matches.
    FOR spec IN SELECT * FROM (VALUES
        ('crm_ai_saved_reports', ARRAY[
            'id:uuid','conversation_record_id:uuid','snapshot_digest:bytea','generation_revision:text',
            'report_title:text','report_payload:jsonb','required_permissions:text[]','required_actions:text[]',
            'created_at:timestamp with time zone=now()'
        ], ARRAY[
            'PRIMARY KEY (id)', 'UNIQUE (conversation_record_id, snapshot_digest)',
            'FOREIGN KEY (conversation_record_id) REFERENCES crm_ai_conversation_records(id) ON DELETE CASCADE',
            $c$CHECK ((btrim(generation_revision) <> ''::text))$c$,
            $c$CHECK ((btrim(report_title) <> ''::text))$c$,
            $c$CHECK ((jsonb_typeof(report_payload) = 'object'::text))$c$,
            'CHECK ((octet_length(snapshot_digest) = 32))'
        ]),
        ('crm_ai_saved_report_files', ARRAY[
            'report_id:uuid','format:character varying(4)','filename:text','content:bytea',
            'created_at:timestamp with time zone=now()'
        ], ARRAY[
            'PRIMARY KEY (report_id, format)',
            'FOREIGN KEY (report_id) REFERENCES crm_ai_saved_reports(id) ON DELETE CASCADE',
            $c$CHECK ((btrim(filename) <> ''::text))$c$,
            $c$CHECK (((format)::text = ANY ((ARRAY['pdf'::character varying, 'docx'::character varying, 'json'::character varying])::text[])))$c$,
            'CHECK ((octet_length(content) > 0))'
        ])
    ) AS expected(name, columns, constraints)
    LOOP
        rel := to_regclass(format('%I.%I', current_schema(), spec.name));
        SELECT array_agg(a.attname || ':' || format_type(a.atttypid,a.atttypmod)
                       || CASE WHEN a.attnotnull THEN '' ELSE ' nullable' END
                       || coalesce('=' || pg_get_expr(d.adbin,d.adrelid),'') ORDER BY a.attnum)
          INTO cols FROM pg_attribute a LEFT JOIN pg_attrdef d
            ON d.adrelid=a.attrelid AND d.adnum=a.attnum
         WHERE a.attrelid=rel AND a.attnum>0 AND NOT a.attisdropped;
        SELECT array_agg(pg_get_constraintdef(oid)) INTO rules FROM pg_constraint
         WHERE conrelid=rel AND contype IN ('p','f','u','c','x');
        IF cols IS DISTINCT FROM spec.columns OR rules IS NULL OR NOT
           (rules @> spec.constraints AND rules <@ spec.constraints) THEN
            RAISE EXCEPTION 'Legacy artifact schema mismatch: %', spec.name;
        END IF;
    END LOOP;
    IF NOT EXISTS (
        SELECT FROM pg_index WHERE indexrelid=to_regclass(format('%I.crm_ai_saved_reports_record_time_idx',current_schema()))
          AND indrelid='crm_ai_saved_reports'::regclass AND indisvalid AND indisready
          AND pg_get_indexdef(indexrelid) = format(
            'CREATE INDEX crm_ai_saved_reports_record_time_idx ON %I.crm_ai_saved_reports USING btree (conversation_record_id, created_at DESC, id DESC)',current_schema())
    ) THEN
        RAISE EXCEPTION 'Legacy artifact report lookup index mismatch';
    END IF;
END
$migration$;
