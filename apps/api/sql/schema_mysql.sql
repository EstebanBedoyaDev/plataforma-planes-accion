-- Generado desde app/models.py (referencia; en el proyecto real usar Alembic)
-- MySQL 8, utf8mb4

CREATE TABLE alert_runs (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	started_at DATETIME NOT NULL, 
	finished_at DATETIME, 
	generated_for DATE, 
	created INTEGER NOT NULL, 
	sent INTEGER NOT NULL, 
	failed INTEGER NOT NULL, 
	discarded INTEGER NOT NULL, 
	stopped_code VARCHAR(20), 
	CONSTRAINT pk_alert_runs PRIMARY KEY (id), 
	CONSTRAINT uq_alert_runs_generated_for UNIQUE (generated_for)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


CREATE TABLE departments (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	code VARCHAR(20) NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	site VARCHAR(120), 
	warn_days INTEGER NOT NULL, 
	active BOOL NOT NULL, 
	kind ENUM('areas','infraestructura','contratistas') NOT NULL DEFAULT 'areas', 
	created_at DATETIME NOT NULL DEFAULT (now()), 
	updated_at DATETIME NOT NULL DEFAULT (now()), 
	CONSTRAINT pk_departments PRIMARY KEY (id), 
	CONSTRAINT uq_departments_code UNIQUE (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


CREATE TABLE login_attempts (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	email VARCHAR(190) NOT NULL, 
	ip VARCHAR(45) NOT NULL, 
	outcome ENUM('ok','fallido','bloqueado') NOT NULL, 
	at DATETIME NOT NULL, 
	CONSTRAINT pk_login_attempts PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_login_attempts_email_ip_at ON login_attempts (email, ip, at);
CREATE INDEX ix_login_attempts_ip_at ON login_attempts (ip, at);

CREATE TABLE login_locks (
	`key` VARCHAR(64) NOT NULL, 
	at DATETIME NOT NULL, 
	CONSTRAINT pk_login_locks PRIMARY KEY (`key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


CREATE TABLE snapshot_runs (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	started_at DATETIME NOT NULL, 
	finished_at DATETIME, 
	snapshot_for DATE NOT NULL, 
	actions INTEGER NOT NULL, 
	reconstructed BOOL NOT NULL, 
	CONSTRAINT pk_snapshot_runs PRIMARY KEY (id), 
	CONSTRAINT uq_snapshot_runs_snapshot_for UNIQUE (snapshot_for)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


CREATE TABLE standards (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	code VARCHAR(40) NOT NULL, 
	version VARCHAR(20) NOT NULL, 
	CONSTRAINT pk_standards PRIMARY KEY (id), 
	CONSTRAINT uq_standards_code_version UNIQUE (code, version)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


CREATE TABLE users (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	email VARCHAR(190), 
	password_hash VARCHAR(255), 
	full_name VARCHAR(160) NOT NULL, 
	global_role ENUM('admin','coordinador_planta','gerencia','usuario') NOT NULL, 
	active BOOL NOT NULL, 
	contractor_manager BOOL NOT NULL DEFAULT '0', 
	contractor_reviewer BOOL NOT NULL DEFAULT '0', 
	created_at DATETIME NOT NULL DEFAULT (now()), 
	updated_at DATETIME NOT NULL DEFAULT (now()), 
	CONSTRAINT pk_users PRIMARY KEY (id), 
	CONSTRAINT uq_users_email UNIQUE (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


CREATE TABLE audit_log (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	entity VARCHAR(40) NOT NULL, 
	entity_id INTEGER NOT NULL, 
	event VARCHAR(40) NOT NULL, 
	user_id INTEGER, 
	at DATETIME NOT NULL DEFAULT (now()), 
	diff JSON, 
	CONSTRAINT pk_audit_log PRIMARY KEY (id), 
	CONSTRAINT fk_audit_log_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_audit_entity ON audit_log (entity, entity_id);

CREATE TABLE audits (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	kind ENUM('inicial','anual','recertificacion','interna','inspeccion','otra') NOT NULL, 
	standard_id INTEGER, 
	certifier VARCHAR(160), 
	closing_meeting_date DATE, 
	notes TEXT, 
	created_at DATETIME NOT NULL DEFAULT (now()), 
	updated_at DATETIME NOT NULL DEFAULT (now()), 
	CONSTRAINT pk_audits PRIMARY KEY (id), 
	CONSTRAINT fk_audits_standard_id_standards FOREIGN KEY(standard_id) REFERENCES standards (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


CREATE TABLE clauses (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	standard_id INTEGER NOT NULL, 
	code VARCHAR(20) NOT NULL, 
	title VARCHAR(255), 
	is_critical BOOL NOT NULL, 
	CONSTRAINT pk_clauses PRIMARY KEY (id), 
	CONSTRAINT uq_clauses_standard_id_code UNIQUE (standard_id, code), 
	CONSTRAINT fk_clauses_standard_id_standards FOREIGN KEY(standard_id) REFERENCES standards (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


CREATE TABLE contractor_import_batches (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	file_name VARCHAR(255) NOT NULL, 
	sha256 VARCHAR(64) NOT NULL, 
	status ENUM('preview','confirmado','descartado') NOT NULL, 
	report JSON NOT NULL, 
	created_by INTEGER, 
	created_at DATETIME NOT NULL, 
	resolved_at DATETIME, 
	CONSTRAINT pk_contractor_import_batches PRIMARY KEY (id), 
	CONSTRAINT fk_contractor_import_batches_created_by_users FOREIGN KEY(created_by) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_contractor_import_batches_sha256 ON contractor_import_batches (sha256);

CREATE TABLE contractor_topic_reviewers (
	topic ENUM('legal','laboral','sso','ambiental','trazabilidad') NOT NULL, 
	user_id INTEGER NOT NULL, 
	CONSTRAINT pk_contractor_topic_reviewers PRIMARY KEY (topic, user_id), 
	CONSTRAINT fk_contractor_topic_reviewers_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_contractor_topic_reviewers_user_id ON contractor_topic_reviewers (user_id);

CREATE TABLE contractors (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	name VARCHAR(160) NOT NULL, 
	name_key VARCHAR(160) NOT NULL, 
	contact_name VARCHAR(160), 
	phone VARCHAR(60), 
	email VARCHAR(190), 
	farm VARCHAR(100), 
	user_area VARCHAR(100), 
	service VARCHAR(160), 
	legal_name VARCHAR(200), 
	tax_id VARCHAR(30), 
	legal_representative VARCHAR(160), 
	workers_assigned INTEGER, 
	workers_total INTEGER, 
	uses_subcontractors BOOL, 
	subcontractors VARCHAR(500), 
	activity_scope ENUM('cultivo_extractora','cadena_suministro','servicio_general'), 
	risk_level ENUM('medio','alto','critico'), 
	active BOOL NOT NULL, 
	template_code VARCHAR(30) NOT NULL, 
	template_version VARCHAR(10) NOT NULL, 
	created_by INTEGER, 
	created_at DATETIME NOT NULL DEFAULT (now()), 
	updated_at DATETIME NOT NULL DEFAULT (now()), 
	CONSTRAINT pk_contractors PRIMARY KEY (id), 
	CONSTRAINT uq_contractors_name_key UNIQUE (name_key), 
	CONSTRAINT fk_contractors_created_by_users FOREIGN KEY(created_by) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


CREATE TABLE responsible_aliases (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	department_id INTEGER NOT NULL, 
	alias_normalized VARCHAR(160) NOT NULL, 
	user_id INTEGER NOT NULL, 
	CONSTRAINT pk_responsible_aliases PRIMARY KEY (id), 
	CONSTRAINT uq_responsible_aliases_department_id_alias_normalized UNIQUE (department_id, alias_normalized), 
	CONSTRAINT fk_responsible_aliases_department_id_departments FOREIGN KEY(department_id) REFERENCES departments (id), 
	CONSTRAINT fk_responsible_aliases_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


CREATE TABLE user_departments (
	user_id INTEGER NOT NULL, 
	department_id INTEGER NOT NULL, 
	`role` ENUM('jefe','responsable','consulta') NOT NULL, 
	CONSTRAINT pk_user_departments PRIMARY KEY (user_id, department_id), 
	CONSTRAINT fk_user_departments_user_id_users FOREIGN KEY(user_id) REFERENCES users (id), 
	CONSTRAINT fk_user_departments_department_id_departments FOREIGN KEY(department_id) REFERENCES departments (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


CREATE TABLE user_invitations (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	created_by INTEGER, 
	created_at DATETIME NOT NULL, 
	expires_at DATETIME NOT NULL, 
	used_at DATETIME, 
	revoked_at DATETIME, 
	CONSTRAINT pk_user_invitations PRIMARY KEY (id), 
	CONSTRAINT fk_user_invitations_user_id_users FOREIGN KEY(user_id) REFERENCES users (id), 
	CONSTRAINT uq_user_invitations_token_hash UNIQUE (token_hash), 
	CONSTRAINT fk_user_invitations_created_by_users FOREIGN KEY(created_by) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_user_invitations_user_id ON user_invitations (user_id);

CREATE TABLE user_sessions (
	id VARCHAR(36) NOT NULL, 
	user_id INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	expires_at DATETIME NOT NULL, 
	revoked_at DATETIME, 
	CONSTRAINT pk_user_sessions PRIMARY KEY (id), 
	CONSTRAINT fk_user_sessions_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_user_sessions_user_id ON user_sessions (user_id);

CREATE TABLE contractor_categories (
	contractor_id INTEGER NOT NULL, 
	category ENUM('transporte_fruta','transporte_aceite','transporte_personal','maquinaria','comedores','seguridad','riego') NOT NULL, 
	CONSTRAINT pk_contractor_categories PRIMARY KEY (contractor_id, category), 
	CONSTRAINT fk_contractor_categories_contractor_id_contractors FOREIGN KEY(contractor_id) REFERENCES contractors (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


CREATE TABLE contractor_contracts (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	contractor_id INTEGER NOT NULL, 
	number VARCHAR(60) NOT NULL, 
	start_date DATE NOT NULL, 
	end_date DATE NOT NULL, 
	file_name VARCHAR(255) NOT NULL, 
	storage_key VARCHAR(36) NOT NULL, 
	mime_type VARCHAR(120) NOT NULL, 
	size_bytes INTEGER NOT NULL, 
	sha256 VARCHAR(64) NOT NULL, 
	uploaded_by INTEGER NOT NULL, 
	uploaded_at DATETIME NOT NULL, 
	CONSTRAINT pk_contractor_contracts PRIMARY KEY (id), 
	CONSTRAINT fk_contractor_contracts_contractor_id_contractors FOREIGN KEY(contractor_id) REFERENCES contractors (id), 
	CONSTRAINT uq_contractor_contracts_storage_key UNIQUE (storage_key), 
	CONSTRAINT fk_contractor_contracts_uploaded_by_users FOREIGN KEY(uploaded_by) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_contractor_contracts_contractor_id ON contractor_contracts (contractor_id);

CREATE TABLE contractor_submissions (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	contractor_id INTEGER NOT NULL, 
	requirement_key VARCHAR(60) NOT NULL, 
	answer ENUM('si','no','na') NOT NULL, 
	commitment_date DATE, 
	note VARCHAR(500), 
	status ENUM('por_revisar','aceptado','rechazado','reemplazada','reabierta','retirada') NOT NULL, 
	submitted_by INTEGER NOT NULL, 
	submitted_at DATETIME NOT NULL, 
	reviewed_by INTEGER, 
	reviewed_at DATETIME, 
	review_comment VARCHAR(500), 
	expires_on DATE, 
	reopened_by INTEGER, 
	reopened_at DATETIME, 
	reopen_reason VARCHAR(500), 
	CONSTRAINT pk_contractor_submissions PRIMARY KEY (id), 
	CONSTRAINT fk_contractor_submissions_contractor_id_contractors FOREIGN KEY(contractor_id) REFERENCES contractors (id), 
	CONSTRAINT fk_contractor_submissions_submitted_by_users FOREIGN KEY(submitted_by) REFERENCES users (id), 
	CONSTRAINT fk_contractor_submissions_reviewed_by_users FOREIGN KEY(reviewed_by) REFERENCES users (id), 
	CONSTRAINT fk_contractor_submissions_reopened_by_users FOREIGN KEY(reopened_by) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_contractor_submissions_req ON contractor_submissions (contractor_id, requirement_key);
CREATE INDEX ix_contractor_submissions_status ON contractor_submissions (status);

CREATE TABLE plans (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	department_id INTEGER NOT NULL, 
	audit_id INTEGER, 
	title VARCHAR(255) NOT NULL, 
	start_date DATE NOT NULL, 
	end_date DATE, 
	status ENUM('borrador','activo','cerrado') NOT NULL, 
	created_at DATETIME NOT NULL DEFAULT (now()), 
	updated_at DATETIME NOT NULL DEFAULT (now()), 
	CONSTRAINT pk_plans PRIMARY KEY (id), 
	CONSTRAINT fk_plans_department_id_departments FOREIGN KEY(department_id) REFERENCES departments (id), 
	CONSTRAINT fk_plans_audit_id_audits FOREIGN KEY(audit_id) REFERENCES audits (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_plans_department_id ON plans (department_id);

CREATE TABLE actions (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	plan_id INTEGER NOT NULL, 
	seq INTEGER NOT NULL, 
	finding TEXT, 
	action_text TEXT NOT NULL, 
	expected_evidence TEXT, 
	finding_type ENUM('nc_mayor','nc_menor','observacion','nc_interna','mejora'), 
	clause_id INTEGER, 
	responsible_id INTEGER, 
	priority ENUM('alta','media','baja') NOT NULL, 
	district VARCHAR(100), 
	farm VARCHAR(100), 
	category VARCHAR(100), 
	area VARCHAR(100), 
	start_date DATE, 
	due_date DATE NOT NULL, 
	original_due_date DATE NOT NULL, 
	status ENUM('pendiente','en_progreso','en_revision','completada','cancelada') NOT NULL, 
	progress_pct INTEGER, 
	submitted_at DATE, 
	completed_at DATE, 
	completion_note VARCHAR(500), 
	recurrence_rule VARCHAR(255), 
	parent_action_id INTEGER, 
	created_at DATETIME NOT NULL DEFAULT (now()), 
	updated_at DATETIME NOT NULL DEFAULT (now()), 
	CONSTRAINT pk_actions PRIMARY KEY (id), 
	CONSTRAINT uq_actions_plan_id_seq UNIQUE (plan_id, seq), 
	CONSTRAINT fk_actions_plan_id_plans FOREIGN KEY(plan_id) REFERENCES plans (id), 
	CONSTRAINT fk_actions_clause_id_clauses FOREIGN KEY(clause_id) REFERENCES clauses (id), 
	CONSTRAINT fk_actions_responsible_id_users FOREIGN KEY(responsible_id) REFERENCES users (id), 
	CONSTRAINT fk_actions_parent_action_id_actions FOREIGN KEY(parent_action_id) REFERENCES actions (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_actions_due_status ON actions (due_date, status);
CREATE INDEX ix_actions_responsible_id ON actions (responsible_id);

CREATE TABLE contractor_files (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	submission_id INTEGER NOT NULL, 
	file_name VARCHAR(255) NOT NULL, 
	storage_key VARCHAR(36) NOT NULL, 
	mime_type VARCHAR(120) NOT NULL, 
	size_bytes INTEGER NOT NULL, 
	sha256 VARCHAR(64) NOT NULL, 
	uploaded_by INTEGER NOT NULL, 
	uploaded_at DATETIME NOT NULL, 
	CONSTRAINT pk_contractor_files PRIMARY KEY (id), 
	CONSTRAINT fk_contractor_files_submission_id_contractor_submissions FOREIGN KEY(submission_id) REFERENCES contractor_submissions (id), 
	CONSTRAINT uq_contractor_files_storage_key UNIQUE (storage_key), 
	CONSTRAINT fk_contractor_files_uploaded_by_users FOREIGN KEY(uploaded_by) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_contractor_files_submission_id ON contractor_files (submission_id);

CREATE TABLE contractor_settings (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	commitments_plan_id INTEGER, 
	commitments_responsible_id INTEGER, 
	updated_at DATETIME NOT NULL, 
	CONSTRAINT pk_contractor_settings PRIMARY KEY (id), 
	CONSTRAINT fk_contractor_settings_commitments_plan_id_plans FOREIGN KEY(commitments_plan_id) REFERENCES plans (id), 
	CONSTRAINT fk_contractor_settings_commitments_responsible_id_users FOREIGN KEY(commitments_responsible_id) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


CREATE TABLE import_batches (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	file_name VARCHAR(255) NOT NULL, 
	sha256 VARCHAR(64) NOT NULL, 
	department_id INTEGER NOT NULL, 
	plan_id INTEGER, 
	profile VARCHAR(30) NOT NULL, 
	status ENUM('preview','confirmado','descartado') NOT NULL, 
	report JSON NOT NULL, 
	created_by INTEGER, 
	created_at DATETIME NOT NULL DEFAULT (now()), 
	resolved_at DATETIME, 
	storage_key VARCHAR(36), 
	size_bytes INTEGER, 
	mime_type VARCHAR(120), 
	CONSTRAINT pk_import_batches PRIMARY KEY (id), 
	CONSTRAINT fk_import_batches_department_id_departments FOREIGN KEY(department_id) REFERENCES departments (id), 
	CONSTRAINT fk_import_batches_plan_id_plans FOREIGN KEY(plan_id) REFERENCES plans (id), 
	CONSTRAINT fk_import_batches_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT uq_import_batches_storage_key UNIQUE (storage_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_import_batches_sha256 ON import_batches (sha256);

CREATE TABLE action_snapshots (
	day DATE NOT NULL, 
	action_id INTEGER NOT NULL, 
	status ENUM('pendiente','en_progreso','en_revision','completada','cancelada') NOT NULL, 
	progress_pct INTEGER, 
	start_date DATE, 
	due_date DATE NOT NULL, 
	CONSTRAINT pk_action_snapshots PRIMARY KEY (day, action_id), 
	CONSTRAINT fk_action_snapshots_action_id_actions FOREIGN KEY(action_id) REFERENCES actions (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_action_snapshots_action_id ON action_snapshots (action_id);

CREATE TABLE comments (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	action_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	body TEXT NOT NULL, 
	created_at DATETIME NOT NULL DEFAULT (now()), 
	CONSTRAINT pk_comments PRIMARY KEY (id), 
	CONSTRAINT fk_comments_action_id_actions FOREIGN KEY(action_id) REFERENCES actions (id), 
	CONSTRAINT fk_comments_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_comments_action_id ON comments (action_id);

CREATE TABLE contractor_commitments (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	contractor_id INTEGER NOT NULL, 
	requirement_key VARCHAR(60) NOT NULL, 
	action_id INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	CONSTRAINT pk_contractor_commitments PRIMARY KEY (id), 
	CONSTRAINT fk_contractor_commitments_contractor_id_contractors FOREIGN KEY(contractor_id) REFERENCES contractors (id), 
	CONSTRAINT uq_contractor_commitments_action_id UNIQUE (action_id), 
	CONSTRAINT fk_contractor_commitments_action_id_actions FOREIGN KEY(action_id) REFERENCES actions (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_contractor_commitments_req ON contractor_commitments (contractor_id, requirement_key);

CREATE TABLE evidences (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	action_id INTEGER NOT NULL, 
	file_name VARCHAR(255) NOT NULL, 
	storage_key VARCHAR(255) NOT NULL, 
	mime_type VARCHAR(120) NOT NULL, 
	size_bytes INTEGER NOT NULL, 
	sha256 VARCHAR(64) NOT NULL, 
	uploaded_by INTEGER NOT NULL, 
	uploaded_at DATETIME NOT NULL DEFAULT (now()), 
	review_status ENUM('pendiente','aprobada','rechazada') NOT NULL, 
	reviewed_by INTEGER, 
	reviewed_at DATETIME, 
	review_comment TEXT, 
	CONSTRAINT pk_evidences PRIMARY KEY (id), 
	CONSTRAINT fk_evidences_action_id_actions FOREIGN KEY(action_id) REFERENCES actions (id), 
	CONSTRAINT uq_evidences_storage_key UNIQUE (storage_key), 
	CONSTRAINT fk_evidences_uploaded_by_users FOREIGN KEY(uploaded_by) REFERENCES users (id), 
	CONSTRAINT fk_evidences_reviewed_by_users FOREIGN KEY(reviewed_by) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_evidences_action_id ON evidences (action_id);

CREATE TABLE notifications (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	action_id INTEGER, 
	plan_id INTEGER, 
	kind VARCHAR(40) NOT NULL, 
	for_date DATE, 
	data JSON, 
	dedupe_key VARCHAR(190) NOT NULL, 
	created_at DATETIME NOT NULL, 
	email_status ENUM('pendiente','enviando','enviado','fallido','descartado','sin_confirmar') NOT NULL, 
	attempts INTEGER NOT NULL, 
	last_error_code VARCHAR(20), 
	claimed_at DATETIME, 
	sent_at DATETIME, 
	email_ref VARCHAR(36), 
	read_at DATETIME, 
	CONSTRAINT pk_notifications PRIMARY KEY (id), 
	CONSTRAINT fk_notifications_user_id_users FOREIGN KEY(user_id) REFERENCES users (id), 
	CONSTRAINT fk_notifications_action_id_actions FOREIGN KEY(action_id) REFERENCES actions (id), 
	CONSTRAINT fk_notifications_plan_id_plans FOREIGN KEY(plan_id) REFERENCES plans (id), 
	CONSTRAINT uq_notifications_dedupe_key UNIQUE (dedupe_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_notifications_email_status_user ON notifications (email_status, user_id);
CREATE INDEX ix_notifications_plan_id ON notifications (plan_id);
CREATE INDEX ix_notifications_user_created ON notifications (user_id, created_at);
CREATE INDEX ix_notifications_user_id ON notifications (user_id);

