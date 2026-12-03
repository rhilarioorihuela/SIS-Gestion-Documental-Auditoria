CREATE TABLE audits (
	code VARCHAR(40) NOT NULL,
	name VARCHAR(250) NOT NULL,
	entity VARCHAR(250) NOT NULL,
	period VARCHAR(60) NOT NULL,
	stage VARCHAR(40) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (code)
);

CREATE TABLE users (
	email VARCHAR(250) NOT NULL,
	name VARCHAR(150) NOT NULL,
	password_hash TEXT NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (email)
);

CREATE TABLE audit_logs (
	actor_id VARCHAR(36) NOT NULL,
	action VARCHAR(60) NOT NULL,
	target VARCHAR(36) NOT NULL,
	created TIMESTAMP WITH TIME ZONE NOT NULL,
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (audit_id, id),
	FOREIGN KEY(actor_id) REFERENCES users (id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_audit_logs_audit_id ON audit_logs (audit_id);

CREATE TABLE audit_members (
	user_id VARCHAR(36) NOT NULL,
	role VARCHAR(20) NOT NULL,
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (audit_id, user_id),
	CHECK (role IN ('jefe', 'integrante')),
	UNIQUE (audit_id, id),
	FOREIGN KEY(user_id) REFERENCES users (id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_audit_members_audit_id ON audit_members (audit_id);

CREATE INDEX ix_audit_members_user_id ON audit_members (user_id);

CREATE TABLE audit_settings (
	holidays JSON NOT NULL,
	calendar_version INTEGER NOT NULL,
	groups JSON NOT NULL,
	drive_root VARCHAR(150),
	ai_enabled BOOLEAN NOT NULL,
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (audit_id),
	UNIQUE (audit_id, id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_audit_settings_audit_id ON audit_settings (audit_id);

CREATE TABLE correspondence (
	direction VARCHAR(10) NOT NULL,
	kind VARCHAR(60) NOT NULL,
	number VARCHAR(120),
	issued DATE,
	entity VARCHAR(250) NOT NULL,
	subject VARCHAR(350) NOT NULL,
	paper_code VARCHAR(80),
	comment TEXT NOT NULL,
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	CHECK (direction IN ('emitida', 'recibida')),
	UNIQUE (audit_id, id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_correspondence_audit_id ON correspondence (audit_id);

CREATE INDEX ix_correspondence_direction ON correspondence (direction);

CREATE INDEX ix_correspondence_number ON correspondence (number);

CREATE INDEX ix_correspondence_paper_code ON correspondence (paper_code);

CREATE TABLE documents (
	name VARCHAR(250) NOT NULL,
	sha256 VARCHAR(64) NOT NULL,
	size BIGINT NOT NULL,
	mime VARCHAR(100) NOT NULL,
	"group" VARCHAR(80) NOT NULL,
	code VARCHAR(80),
	status VARCHAR(20) NOT NULL,
	created TIMESTAMP WITH TIME ZONE NOT NULL,
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (audit_id, sha256),
	UNIQUE (audit_id, id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_documents_audit_id ON documents (audit_id);

CREATE INDEX ix_documents_sha256 ON documents (sha256);

CREATE TABLE import_batches (
	kind VARCHAR(25) NOT NULL,
	sha256 VARCHAR(64) NOT NULL,
	filename VARCHAR(250) NOT NULL,
	counts JSON NOT NULL,
	created TIMESTAMP WITH TIME ZONE NOT NULL,
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (audit_id, kind, sha256),
	UNIQUE (audit_id, id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_import_batches_audit_id ON import_batches (audit_id);

CREATE TABLE correspondence_links (
	source_id VARCHAR(36) NOT NULL,
	target_id VARCHAR(36) NOT NULL,
	kind VARCHAR(40) NOT NULL,
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(audit_id, source_id) REFERENCES correspondence (audit_id, id),
	FOREIGN KEY(audit_id, target_id) REFERENCES correspondence (audit_id, id),
	UNIQUE (audit_id, source_id, target_id, kind),
	UNIQUE (audit_id, id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_correspondence_links_audit_id ON correspondence_links (audit_id);

CREATE INDEX ix_correspondence_links_target_id ON correspondence_links (target_id);

CREATE TABLE document_versions (
	document_id VARCHAR(36) NOT NULL,
	number INTEGER NOT NULL,
	sha256 VARCHAR(64) NOT NULL,
	storage_key TEXT NOT NULL,
	provider VARCHAR(20) NOT NULL,
	drive_revision VARCHAR(120),
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(audit_id, document_id) REFERENCES documents (audit_id, id),
	UNIQUE (audit_id, document_id, id),
	UNIQUE (audit_id, document_id, number),
	UNIQUE (audit_id, id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_document_versions_audit_id ON document_versions (audit_id);

CREATE INDEX ix_document_versions_document_id ON document_versions (document_id);

CREATE TABLE import_rows (
	batch_id VARCHAR(36) NOT NULL,
	sheet VARCHAR(100) NOT NULL,
	row INTEGER NOT NULL,
	values JSON NOT NULL,
	issues JSON NOT NULL,
	proposed JSON NOT NULL,
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(audit_id, batch_id) REFERENCES import_batches (audit_id, id),
	UNIQUE (audit_id, batch_id, sheet, row),
	UNIQUE (audit_id, id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_import_rows_audit_id ON import_rows (audit_id);

CREATE INDEX ix_import_rows_batch_id ON import_rows (batch_id);

CREATE TABLE packages (
	document_id VARCHAR(36) NOT NULL,
	code VARCHAR(80),
	created TIMESTAMP WITH TIME ZONE NOT NULL,
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(audit_id, document_id) REFERENCES documents (audit_id, id),
	UNIQUE (audit_id, id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_packages_audit_id ON packages (audit_id);

CREATE INDEX ix_packages_document_id ON packages (document_id);

CREATE TABLE receipts (
	letter_id VARCHAR(36) NOT NULL,
	received DATE,
	channel VARCHAR(60) NOT NULL,
	sgd_codes JSON NOT NULL,
	completeness VARCHAR(20) NOT NULL,
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(audit_id, letter_id) REFERENCES correspondence (audit_id, id),
	UNIQUE (audit_id, id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_receipts_audit_id ON receipts (audit_id);

CREATE INDEX ix_receipts_letter_id ON receipts (letter_id);

CREATE TABLE requests (
	letter_id VARCHAR(36) NOT NULL,
	legacy_code VARCHAR(80),
	business_days INTEGER NOT NULL,
	explicit_due DATE,
	original_due DATE,
	calendar_version INTEGER,
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(audit_id, letter_id) REFERENCES correspondence (audit_id, id),
	UNIQUE (audit_id, letter_id),
	UNIQUE (audit_id, id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_requests_audit_id ON requests (audit_id);

CREATE TABLE deadline_extensions (
	request_id VARCHAR(36) NOT NULL,
	reference VARCHAR(150) NOT NULL,
	decision VARCHAR(20) NOT NULL,
	effective DATE,
	granted_due DATE,
	created TIMESTAMP WITH TIME ZONE NOT NULL,
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(audit_id, request_id) REFERENCES requests (audit_id, id),
	UNIQUE (audit_id, id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_deadline_extensions_audit_id ON deadline_extensions (audit_id);

CREATE INDEX ix_deadline_extensions_request_id ON deadline_extensions (request_id);

CREATE TABLE document_chunks (
	document_id VARCHAR(36) NOT NULL,
	version_id VARCHAR(36) NOT NULL,
	ordinal INTEGER NOT NULL,
	text TEXT NOT NULL,
	anchor VARCHAR(300) NOT NULL,
	extractor VARCHAR(60) NOT NULL,
	extractor_version VARCHAR(30) NOT NULL,
	method VARCHAR(20) NOT NULL,
	quality VARCHAR(30),
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(audit_id, document_id, version_id) REFERENCES document_versions (audit_id, document_id, id),
	UNIQUE (audit_id, version_id, ordinal),
	UNIQUE (audit_id, document_id, id),
	UNIQUE (audit_id, id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_document_chunks_audit_id ON document_chunks (audit_id);

CREATE INDEX ix_document_chunks_document_id ON document_chunks (document_id);

CREATE TABLE document_occurrences (
	document_id VARCHAR(36) NOT NULL,
	letter_id VARCHAR(36),
	receipt_id VARCHAR(36),
	package_id VARCHAR(36),
	path TEXT NOT NULL,
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(audit_id, document_id) REFERENCES documents (audit_id, id),
	FOREIGN KEY(audit_id, letter_id) REFERENCES correspondence (audit_id, id),
	FOREIGN KEY(audit_id, receipt_id) REFERENCES receipts (audit_id, id),
	FOREIGN KEY(audit_id, package_id) REFERENCES packages (audit_id, id),
	UNIQUE (audit_id, package_id, path),
	UNIQUE (audit_id, id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_document_occurrences_audit_id ON document_occurrences (audit_id);

CREATE INDEX ix_document_occurrences_document_id ON document_occurrences (document_id);

CREATE TABLE notifications (
	request_id VARCHAR(36) NOT NULL,
	document_id VARCHAR(36),
	effective DATE NOT NULL,
	channel VARCHAR(60) NOT NULL,
	reference VARCHAR(150) NOT NULL,
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(audit_id, request_id) REFERENCES requests (audit_id, id),
	FOREIGN KEY(audit_id, document_id) REFERENCES documents (audit_id, id),
	UNIQUE (audit_id, request_id),
	UNIQUE (audit_id, id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_notifications_audit_id ON notifications (audit_id);

CREATE TABLE request_items (
	request_id VARCHAR(36) NOT NULL,
	parent_id VARCHAR(36),
	numeral VARCHAR(40) NOT NULL,
	text TEXT NOT NULL,
	position INTEGER NOT NULL,
	revisions JSON NOT NULL,
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(audit_id, request_id) REFERENCES requests (audit_id, id),
	UNIQUE (audit_id, request_id, id),
	FOREIGN KEY(audit_id, request_id, parent_id) REFERENCES request_items (audit_id, request_id, id),
	UNIQUE (audit_id, request_id, numeral),
	UNIQUE (audit_id, id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_request_items_audit_id ON request_items (audit_id);

CREATE INDEX ix_request_items_request_id ON request_items (request_id);

CREATE TABLE chunk_embeddings (
	chunk_id VARCHAR(36) NOT NULL,
	model VARCHAR(100) NOT NULL,
	model_version VARCHAR(80) NOT NULL,
	dimension INTEGER NOT NULL,
	vector VECTOR(1536) NOT NULL,
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(audit_id, chunk_id) REFERENCES document_chunks (audit_id, id),
	UNIQUE (audit_id, chunk_id, model, model_version, dimension),
	CHECK (dimension = 1536),
	UNIQUE (audit_id, id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_chunk_embeddings_audit_id ON chunk_embeddings (audit_id);

CREATE INDEX ix_chunk_embeddings_chunk_id ON chunk_embeddings (chunk_id);

CREATE TABLE coverage_assessments (
	item_id VARCHAR(36) NOT NULL,
	number INTEGER NOT NULL,
	coverage VARCHAR(30) NOT NULL,
	missing TEXT NOT NULL,
	limitations TEXT NOT NULL,
	citations JSON NOT NULL,
	author_id VARCHAR(36),
	origin VARCHAR(30) NOT NULL,
	stale BOOLEAN NOT NULL,
	created TIMESTAMP WITH TIME ZONE NOT NULL,
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(audit_id, item_id) REFERENCES request_items (audit_id, id),
	UNIQUE (audit_id, item_id, number),
	UNIQUE (audit_id, id),
	FOREIGN KEY(author_id) REFERENCES users (id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_coverage_assessments_audit_id ON coverage_assessments (audit_id);

CREATE INDEX ix_coverage_assessments_item_id ON coverage_assessments (item_id);

CREATE TABLE item_requirements (
	item_id VARCHAR(36) NOT NULL,
	text TEXT NOT NULL,
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(audit_id, item_id) REFERENCES request_items (audit_id, id),
	UNIQUE (audit_id, id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_item_requirements_audit_id ON item_requirements (audit_id);

CREATE INDEX ix_item_requirements_item_id ON item_requirements (item_id);

CREATE TABLE jobs (
	document_id VARCHAR(36) NOT NULL,
	occurrence_id VARCHAR(36) NOT NULL,
	package_id VARCHAR(36),
	status VARCHAR(20) NOT NULL,
	attempts INTEGER NOT NULL,
	errors JSON NOT NULL,
	progress INTEGER NOT NULL,
	updated TIMESTAMP WITH TIME ZONE NOT NULL,
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(audit_id, document_id) REFERENCES documents (audit_id, id),
	FOREIGN KEY(audit_id, package_id) REFERENCES packages (audit_id, id),
	FOREIGN KEY(audit_id, occurrence_id) REFERENCES document_occurrences (audit_id, id),
	UNIQUE (audit_id, occurrence_id),
	UNIQUE (audit_id, id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_jobs_audit_id ON jobs (audit_id);

CREATE TABLE request_item_evidence (
	item_id VARCHAR(36),
	request_id VARCHAR(36) NOT NULL,
	document_id VARCHAR(36) NOT NULL,
	chunk_id VARCHAR(36),
	source VARCHAR(30) NOT NULL,
	justification TEXT NOT NULL,
	state VARCHAR(20) NOT NULL,
	reviewer_id VARCHAR(36),
	created TIMESTAMP WITH TIME ZONE NOT NULL,
	audit_id VARCHAR(36) NOT NULL,
	id VARCHAR(36) NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(audit_id, item_id) REFERENCES request_items (audit_id, id),
	FOREIGN KEY(audit_id, request_id) REFERENCES requests (audit_id, id),
	FOREIGN KEY(audit_id, request_id, item_id) REFERENCES request_items (audit_id, request_id, id),
	FOREIGN KEY(audit_id, document_id) REFERENCES documents (audit_id, id),
	FOREIGN KEY(audit_id, document_id, chunk_id) REFERENCES document_chunks (audit_id, document_id, id),
	UNIQUE (audit_id, id),
	FOREIGN KEY(reviewer_id) REFERENCES users (id),
	FOREIGN KEY(audit_id) REFERENCES audits (id)
);

CREATE INDEX ix_request_item_evidence_audit_id ON request_item_evidence (audit_id);

CREATE INDEX ix_request_item_evidence_item_id ON request_item_evidence (item_id);

CREATE INDEX ix_request_item_evidence_request_id ON request_item_evidence (request_id);
