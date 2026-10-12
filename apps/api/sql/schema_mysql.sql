-- Generado desde app/models.py (referencia; en el proyecto real usar Alembic)
-- MySQL 8, utf8mb4

CREATE TABLE departments (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	code VARCHAR(20) NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	site VARCHAR(120), 
	warn_days INTEGER NOT NULL, 
	active BOOL NOT NULL, 
	created_at DATETIME NOT NULL DEFAULT (now()), 
	updated_at DATETIME NOT NULL DEFAULT (now()), 
	PRIMARY KEY (id), 
	UNIQUE (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


CREATE TABLE standards (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	code VARCHAR(40) NOT NULL, 
	version VARCHAR(20) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (code, version)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


CREATE TABLE users (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	email VARCHAR(190), 
	full_name VARCHAR(160) NOT NULL, 
	password_hash VARCHAR(255), 
	global_role ENUM('admin','gerencia','usuario') NOT NULL, 
	active BOOL NOT NULL, 
	created_at DATETIME NOT NULL DEFAULT (now()), 
	updated_at DATETIME NOT NULL DEFAULT (now()), 
	PRIMARY KEY (id), 
	UNIQUE (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


CREATE TABLE audit_log (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	entity VARCHAR(40) NOT NULL, 
	entity_id INTEGER NOT NULL, 
	event VARCHAR(40) NOT NULL, 
	user_id INTEGER, 
	at DATETIME NOT NULL DEFAULT (now()), 
	diff JSON, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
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
	PRIMARY KEY (id), 
	FOREIGN KEY(standard_id) REFERENCES standards (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


CREATE TABLE clauses (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	standard_id INTEGER NOT NULL, 
	code VARCHAR(20) NOT NULL, 
	title VARCHAR(255), 
	is_critical BOOL NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (standard_id, code), 
	FOREIGN KEY(standard_id) REFERENCES standards (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


CREATE TABLE responsible_aliases (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	alias_normalized VARCHAR(160) NOT NULL, 
	user_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (alias_normalized), 
	FOREIGN KEY(user_id) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


CREATE TABLE user_departments (
	user_id INTEGER NOT NULL, 
	department_id INTEGER NOT NULL, 
	`role` ENUM('coordinador','responsable','consulta') NOT NULL, 
	PRIMARY KEY (user_id, department_id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	FOREIGN KEY(department_id) REFERENCES departments (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


CREATE TABLE plans (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	department_id INTEGER NOT NULL, 
	audit_id INTEGER, 
	title VARCHAR(255) NOT NULL, 
	start_date DATE NOT NULL, 
	status ENUM('borrador','activo','cerrado') NOT NULL, 
	created_at DATETIME NOT NULL DEFAULT (now()), 
	updated_at DATETIME NOT NULL DEFAULT (now()), 
	PRIMARY KEY (id), 
	FOREIGN KEY(department_id) REFERENCES departments (id), 
	FOREIGN KEY(audit_id) REFERENCES audits (id)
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
	start_date DATE, 
	due_date DATE NOT NULL, 
	original_due_date DATE NOT NULL, 
	status ENUM('pendiente','en_progreso','en_revision','completada','cancelada') NOT NULL, 
	progress_pct INTEGER, 
	submitted_at DATE, 
	completed_at DATE, 
	recurrence_rule VARCHAR(255), 
	parent_action_id INTEGER, 
	created_at DATETIME NOT NULL DEFAULT (now()), 
	updated_at DATETIME NOT NULL DEFAULT (now()), 
	PRIMARY KEY (id), 
	UNIQUE (plan_id, seq), 
	FOREIGN KEY(plan_id) REFERENCES plans (id), 
	FOREIGN KEY(clause_id) REFERENCES clauses (id), 
	FOREIGN KEY(responsible_id) REFERENCES users (id), 
	FOREIGN KEY(parent_action_id) REFERENCES actions (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_actions_due_status ON actions (due_date, status);
CREATE INDEX ix_actions_responsible_id ON actions (responsible_id);

CREATE TABLE import_batches (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	file_name VARCHAR(255) NOT NULL, 
	sha256 VARCHAR(64) NOT NULL, 
	department_id INTEGER, 
	plan_id INTEGER, 
	status ENUM('preview','confirmado','descartado') NOT NULL, 
	report JSON NOT NULL, 
	created_by INTEGER, 
	created_at DATETIME NOT NULL DEFAULT (now()), 
	PRIMARY KEY (id), 
	FOREIGN KEY(department_id) REFERENCES departments (id), 
	FOREIGN KEY(plan_id) REFERENCES plans (id), 
	FOREIGN KEY(created_by) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_import_batches_sha256 ON import_batches (sha256);

CREATE TABLE comments (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	action_id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	body TEXT NOT NULL, 
	created_at DATETIME NOT NULL DEFAULT (now()), 
	PRIMARY KEY (id), 
	FOREIGN KEY(action_id) REFERENCES actions (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_comments_action_id ON comments (action_id);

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
	PRIMARY KEY (id), 
	FOREIGN KEY(action_id) REFERENCES actions (id), 
	UNIQUE (storage_key), 
	FOREIGN KEY(uploaded_by) REFERENCES users (id), 
	FOREIGN KEY(reviewed_by) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_evidences_action_id ON evidences (action_id);

CREATE TABLE notifications (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	action_id INTEGER, 
	kind VARCHAR(40) NOT NULL, 
	channel ENUM('app','email') NOT NULL, 
	dedupe_key VARCHAR(190) NOT NULL, 
	created_at DATETIME NOT NULL DEFAULT (now()), 
	sent_at DATETIME, 
	read_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id), 
	FOREIGN KEY(action_id) REFERENCES actions (id), 
	UNIQUE (dedupe_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE INDEX ix_notifications_user_id ON notifications (user_id);

