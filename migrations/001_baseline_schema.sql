CREATE TABLE `app_user` (
  `user_sk`       BIGINT        NOT NULL AUTO_INCREMENT,
  `email`         VARCHAR(320)  NOT NULL,
  `display_name`  VARCHAR(256)  NOT NULL,
  `persona_type`  ENUM('Publisher','Contributor','Viewer','Admin') NOT NULL DEFAULT 'Viewer',
  `license_key`   VARCHAR(64)   NULL,
  `is_active`     TINYINT(1)    NOT NULL DEFAULT 1,
  `created_at`    DATETIME(6)   NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `updated_at`    DATETIME(6)   NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`user_sk`),
  UNIQUE KEY `uk_app_user_email` (`email`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `project_file` (
  `file_guid`         CHAR(36)      NOT NULL,
  `project_name`      VARCHAR(512)  NOT NULL,
  `file_name`         VARCHAR(512)  NULL,
  `status`            ENUM('CheckedOut','Synced','CheckedIn') NOT NULL DEFAULT 'CheckedIn',
  `project_timezone`  VARCHAR(64)   NULL,
  `last_snapshot_at`  DATETIME(6)   NULL,
  `last_updated_by`   BIGINT        NULL,
  `is_archived`       TINYINT(1)    NOT NULL DEFAULT 0,
  `created_at`        DATETIME(6)   NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `updated_at`        DATETIME(6)   NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`file_guid`),
  KEY `ix_project_file_archived` (`is_archived`),
  CONSTRAINT `fk_project_file_user` FOREIGN KEY (`last_updated_by`)
    REFERENCES `app_user` (`user_sk`) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `project_lock` (
  `file_guid`     CHAR(36)      NOT NULL,
  `locked_by`     BIGINT        NOT NULL,
  `locked_at`     DATETIME(6)   NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `machine_name`  VARCHAR(128)  NULL,
  `last_ping_at`  DATETIME(6)   NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`file_guid`),
  KEY `ix_project_lock_ping` (`last_ping_at`),
  KEY `ix_project_lock_user` (`locked_by`),
  CONSTRAINT `fk_project_lock_file` FOREIGN KEY (`file_guid`)
    REFERENCES `project_file` (`file_guid`) ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT `fk_project_lock_user` FOREIGN KEY (`locked_by`)
    REFERENCES `app_user` (`user_sk`) ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `ingest_batch` (
  `batch_id`            BIGINT        NOT NULL AUTO_INCREMENT,
  `file_guid`           CHAR(36)      NOT NULL,
  `export_id`           CHAR(36)      NULL,
  `schema_version`      TINYINT       NOT NULL DEFAULT 1,
  `exported_at`         DATETIME(6)   NULL,
  `received_at`         DATETIME(6)   NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `user_id`             BIGINT        NOT NULL,
  `claimed_user_name`   VARCHAR(256)  NULL,
  `client_version`      VARCHAR(32)   NULL,
  `payload_hash`        CHAR(64)      NOT NULL,
  `task_count_claimed`  INT           NULL,
  `task_count_actual`   INT           NOT NULL,
  `status`              ENUM('Received','Rejected','Accepted','Duplicate') NOT NULL DEFAULT 'Received',
  `reject_code`         VARCHAR(64)   NULL,
  `raw_payload`         JSON          NULL,
  PRIMARY KEY (`batch_id`),
  UNIQUE KEY `uk_ingest_batch_export` (`file_guid`, `export_id`),
  KEY `ix_ingest_batch_hash` (`file_guid`, `payload_hash`),
  KEY `ix_ingest_batch_status` (`file_guid`, `status`, `received_at`),
  KEY `ix_ingest_batch_user` (`user_id`),
  CONSTRAINT `fk_ingest_batch_file` FOREIGN KEY (`file_guid`)
    REFERENCES `project_file` (`file_guid`) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT `fk_ingest_batch_user` FOREIGN KEY (`user_id`)
    REFERENCES `app_user` (`user_sk`) ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `ingest_error` (
  `error_sk`    BIGINT        NOT NULL AUTO_INCREMENT,
  `batch_id`    BIGINT        NOT NULL,
  `task_index`  INT           NULL,
  `task_uid`    INT           NULL,
  `field_name`  VARCHAR(128)  NULL,
  `error_code`  VARCHAR(64)   NOT NULL,
  `detail`      TEXT          NULL,
  PRIMARY KEY (`error_sk`),
  KEY `ix_ingest_error_batch` (`batch_id`),
  CONSTRAINT `fk_ingest_error_batch` FOREIGN KEY (`batch_id`)
    REFERENCES `ingest_batch` (`batch_id`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `field_catalog` (
  `field_name`          VARCHAR(128)  NOT NULL,
  `ms_project_id`       BIGINT        NULL,
  `data_type`           ENUM('TEXT','NUMBER','CURRENCY','DATE','DURATION','FLAG','OUTLINECODE','JSON') NULL,
  `is_custom`           TINYINT(1)    NOT NULL DEFAULT 0,
  `first_seen_at`       DATETIME(6)   NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `first_seen_batch_id` BIGINT        NULL,
  PRIMARY KEY (`field_name`),
  KEY `ix_field_catalog_custom` (`is_custom`),
  KEY `ix_field_catalog_batch` (`first_seen_batch_id`),
  CONSTRAINT `fk_field_catalog_batch` FOREIGN KEY (`first_seen_batch_id`)
    REFERENCES `ingest_batch` (`batch_id`) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `project_field` (
  `file_guid`           CHAR(36)      NOT NULL,
  `field_name`          VARCHAR(128)  NOT NULL,
  `display_name`        VARCHAR(256)  NULL,
  `data_type`           VARCHAR(20)   NULL,
  `non_empty_count`     INT           NOT NULL DEFAULT 0,
  `force_visible`       TINYINT(1)    NOT NULL DEFAULT 0,
  `first_seen_at`       DATETIME(6)   NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  `last_seen_batch_id`  BIGINT        NULL,
  PRIMARY KEY (`file_guid`, `field_name`),
  KEY `ix_project_field_visible` (`file_guid`, `non_empty_count`),
  KEY `ix_project_field_name` (`field_name`),
  KEY `ix_project_field_batch` (`last_seen_batch_id`),
  CONSTRAINT `fk_project_field_file` FOREIGN KEY (`file_guid`)
    REFERENCES `project_file` (`file_guid`) ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT `fk_project_field_catalog` FOREIGN KEY (`field_name`)
    REFERENCES `field_catalog` (`field_name`) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT `fk_project_field_batch` FOREIGN KEY (`last_seen_batch_id`)
    REFERENCES `ingest_batch` (`batch_id`) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `task_current` (
  `task_sk`           BIGINT        NOT NULL AUTO_INCREMENT,
  `file_guid`         CHAR(36)      NOT NULL,
  `task_uid`          INT           NOT NULL,
  `task_id`           VARCHAR(64)   NULL,
  `wbs`               VARCHAR(128)  NULL,
  `task_name`         VARCHAR(512)  NULL,
  `start_dt`          DATETIME      NULL,
  `finish_dt`         DATETIME      NULL,
  `duration_txt`      VARCHAR(50)   NULL,
  `percent_complete`  DECIMAL(5,2)  NULL,
  `cost`              DECIMAL(18,2) NULL,
  `work_txt`          VARCHAR(50)   NULL,
  `outline_level`     INT           NULL,
  `is_summary`        TINYINT(1)    NULL,
  `is_milestone`      TINYINT(1)    NULL,
  `fields`            JSON          NULL,
  `content_hash`      CHAR(64)      NOT NULL,
  `revision_no`       INT           NOT NULL DEFAULT 1,
  `is_deleted`        TINYINT(1)    NOT NULL DEFAULT 0,
  `deleted_at`        DATETIME(6)   NULL,
  `last_changed_at`   DATETIME(6)   NULL,
  `last_changed_by`   BIGINT        NULL,
  PRIMARY KEY (`task_sk`),
  UNIQUE KEY `uk_task_current` (`file_guid`, `task_uid`),
  KEY `ix_task_current_live` (`file_guid`, `is_deleted`),
  KEY `ix_task_current_phase` (`file_guid`, `outline_level`, `is_summary`),
  KEY `ix_task_current_dates` (`file_guid`, `start_dt`, `finish_dt`),
  KEY `ix_task_current_user` (`last_changed_by`),
  CONSTRAINT `fk_task_current_file` FOREIGN KEY (`file_guid`)
    REFERENCES `project_file` (`file_guid`) ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT `fk_task_current_user` FOREIGN KEY (`last_changed_by`)
    REFERENCES `app_user` (`user_sk`) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT `ck_task_current_pct` CHECK (`percent_complete` IS NULL
    OR (`percent_complete` >= 0 AND `percent_complete` <= 100))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `task_history` (
  `history_sk`        BIGINT        NOT NULL AUTO_INCREMENT,
  `batch_id`          BIGINT        NOT NULL,
  `task_sk`           BIGINT        NULL,
  `file_guid`         CHAR(36)      NOT NULL,
  `task_uid`          INT           NOT NULL,
  `task_id`           VARCHAR(64)   NULL,
  `wbs`               VARCHAR(128)  NULL,
  `task_name`         VARCHAR(512)  NULL,
  `start_dt`          DATETIME      NULL,
  `finish_dt`         DATETIME      NULL,
  `duration_txt`      VARCHAR(50)   NULL,
  `percent_complete`  DECIMAL(5,2)  NULL,
  `cost`              DECIMAL(18,2) NULL,
  `work_txt`          VARCHAR(50)   NULL,
  `outline_level`     INT           NULL,
  `is_summary`        TINYINT(1)    NULL,
  `is_milestone`      TINYINT(1)    NULL,
  `fields`            JSON          NULL,
  `content_hash`      CHAR(64)      NOT NULL,
  `revision_no`       INT           NOT NULL,
  `is_deleted`        TINYINT(1)    NOT NULL DEFAULT 0,
  `changed_by`        BIGINT        NULL,
  `valid_from`        DATETIME(6)   NOT NULL,
  `valid_to`          DATETIME(6)   NULL,
  PRIMARY KEY (`history_sk`),
  KEY `ix_task_history_asat` (`file_guid`, `task_uid`, `valid_from`),
  KEY `ix_task_history_batch` (`batch_id`),
  KEY `ix_task_history_task` (`task_sk`),
  KEY `ix_task_history_user` (`changed_by`),
  CONSTRAINT `fk_task_history_file` FOREIGN KEY (`file_guid`)
    REFERENCES `project_file` (`file_guid`) ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT `fk_task_history_batch` FOREIGN KEY (`batch_id`)
    REFERENCES `ingest_batch` (`batch_id`) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT `fk_task_history_task` FOREIGN KEY (`task_sk`)
    REFERENCES `task_current` (`task_sk`) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT `fk_task_history_user` FOREIGN KEY (`changed_by`)
    REFERENCES `app_user` (`user_sk`) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `resource` (
  `resource_sk`     BIGINT        NOT NULL AUTO_INCREMENT,
  `file_guid`       CHAR(36)      NOT NULL,
  `resource_uid`    INT           NOT NULL,
  `resource_name`   VARCHAR(256)  NOT NULL,
  `type`            ENUM('Work','Material','Cost') NULL,
  `standard_rate`   DECIMAL(18,4) NULL,
  `is_deleted`      TINYINT(1)    NOT NULL DEFAULT 0,
  PRIMARY KEY (`resource_sk`),
  UNIQUE KEY `uk_resource` (`file_guid`, `resource_uid`),
  CONSTRAINT `fk_resource_file` FOREIGN KEY (`file_guid`)
    REFERENCES `project_file` (`file_guid`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `task_assignment` (
  `assignment_sk`   BIGINT        NOT NULL AUTO_INCREMENT,
  `file_guid`       CHAR(36)      NOT NULL,
  `task_uid`        INT           NOT NULL,
  `resource_uid`    INT           NULL,
  `resource_name`   VARCHAR(256)  NULL,
  `units`           DECIMAL(9,4)  NULL,
  `work_txt`        VARCHAR(50)   NULL,
  `actual_work_txt` VARCHAR(50)   NULL,
  `is_deleted`      TINYINT(1)    NOT NULL DEFAULT 0,
  PRIMARY KEY (`assignment_sk`),
  UNIQUE KEY `uk_task_assignment` (`file_guid`, `task_uid`, `resource_uid`),
  KEY `ix_task_assignment_task` (`file_guid`, `task_uid`),
  KEY `ix_task_assignment_res` (`file_guid`, `resource_uid`),
  CONSTRAINT `fk_task_assignment_file` FOREIGN KEY (`file_guid`)
    REFERENCES `project_file` (`file_guid`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `task_dependency` (
  `dependency_sk`     BIGINT      NOT NULL AUTO_INCREMENT,
  `file_guid`         CHAR(36)    NOT NULL,
  `predecessor_uid`   INT         NOT NULL,
  `successor_uid`     INT         NOT NULL,
  `type`              ENUM('FS','SS','FF','SF') NOT NULL DEFAULT 'FS',
  `lag`               VARCHAR(50) NULL,
  `is_deleted`        TINYINT(1)  NOT NULL DEFAULT 0,
  PRIMARY KEY (`dependency_sk`),
  UNIQUE KEY `uk_task_dependency` (`file_guid`, `predecessor_uid`, `successor_uid`),
  KEY `ix_task_dependency_succ` (`file_guid`, `successor_uid`),
  CONSTRAINT `fk_task_dependency_file` FOREIGN KEY (`file_guid`)
    REFERENCES `project_file` (`file_guid`) ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT `ck_task_dependency_self` CHECK (`predecessor_uid` <> `successor_uid`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `risk` (
  `risk_sk`           BIGINT        NOT NULL AUTO_INCREMENT,
  `file_guid`         CHAR(36)      NOT NULL,
  `task_uid`          INT           NOT NULL,
  `is_risk`           TINYINT(1)    NULL,
  `description`       VARCHAR(1024) NULL,
  `impact`            VARCHAR(64)   NULL,
  `probability`       VARCHAR(64)   NULL,
  `status`            VARCHAR(64)   NULL,
  `owner`             VARCHAR(256)  NULL,
  `mitigation_plan`   VARCHAR(1024) NULL,
  `is_deleted`        TINYINT(1)    NOT NULL DEFAULT 0,
  PRIMARY KEY (`risk_sk`),
  UNIQUE KEY `uk_risk` (`file_guid`, `task_uid`),
  KEY `ix_risk_status` (`file_guid`, `status`),
  CONSTRAINT `fk_risk_file` FOREIGN KEY (`file_guid`)
    REFERENCES `project_file` (`file_guid`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `task_field_change` (
  `change_sk`     BIGINT        NOT NULL AUTO_INCREMENT,
  `batch_id`      BIGINT        NULL,
  `file_guid`     CHAR(36)      NOT NULL,
  `task_uid`      INT           NOT NULL,
  `field_name`    VARCHAR(128)  NOT NULL,
  `old_value`     TEXT          NULL,
  `new_value`     TEXT          NULL,
  `change_type`   ENUM('ADD','MODIFY','CLEAR') NOT NULL,
  `source`        ENUM('DESKTOP','WEB','ADMIN') NOT NULL DEFAULT 'DESKTOP',
  `changed_by`    BIGINT        NULL,
  `changed_at`    DATETIME(6)   NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`change_sk`),
  KEY `ix_tfc_task` (`file_guid`, `task_uid`, `changed_at`),
  KEY `ix_tfc_batch` (`batch_id`),
  KEY `ix_tfc_field` (`file_guid`, `field_name`, `changed_at`),
  KEY `ix_tfc_user` (`changed_by`, `changed_at`),
  CONSTRAINT `fk_tfc_file` FOREIGN KEY (`file_guid`)
    REFERENCES `project_file` (`file_guid`) ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT `fk_tfc_batch` FOREIGN KEY (`batch_id`)
    REFERENCES `ingest_batch` (`batch_id`) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT `fk_tfc_user` FOREIGN KEY (`changed_by`)
    REFERENCES `app_user` (`user_sk`) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `task_event` (
  `event_sk`    BIGINT      NOT NULL AUTO_INCREMENT,
  `batch_id`    BIGINT      NULL,
  `file_guid`   CHAR(36)    NOT NULL,
  `task_uid`    INT         NOT NULL,
  `event`       ENUM('CREATED','UPDATED','DELETED','RESTORED','REPARENTED') NOT NULL,
  `source`      ENUM('DESKTOP','WEB','ADMIN') NOT NULL DEFAULT 'DESKTOP',
  `changed_by`  BIGINT      NULL,
  `changed_at`  DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (`event_sk`),
  KEY `ix_task_event_task` (`file_guid`, `task_uid`, `changed_at`),
  KEY `ix_task_event_batch` (`batch_id`),
  KEY `ix_task_event_user` (`changed_by`),
  CONSTRAINT `fk_task_event_file` FOREIGN KEY (`file_guid`)
    REFERENCES `project_file` (`file_guid`) ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT `fk_task_event_batch` FOREIGN KEY (`batch_id`)
    REFERENCES `ingest_batch` (`batch_id`) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT `fk_task_event_user` FOREIGN KEY (`changed_by`)
    REFERENCES `app_user` (`user_sk`) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `user_project_permission` (
  `user_sk`             BIGINT        NOT NULL,
  `file_guid`           CHAR(36)      NOT NULL,
  `role`                ENUM('Input','Viewer') NOT NULL DEFAULT 'Viewer',
  `can_view_costs`      TINYINT(1)    NOT NULL DEFAULT 1,
  `can_view_all_tasks`  TINYINT(1)    NOT NULL DEFAULT 1,
  `sensitive_fields`    JSON          NULL,
  PRIMARY KEY (`user_sk`, `file_guid`),
  KEY `ix_upp_file` (`file_guid`),
  CONSTRAINT `fk_upp_user` FOREIGN KEY (`user_sk`)
    REFERENCES `app_user` (`user_sk`) ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT `fk_upp_file` FOREIGN KEY (`file_guid`)
    REFERENCES `project_file` (`file_guid`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

INSERT IGNORE INTO `field_catalog` (`field_name`, `data_type`, `is_custom`) VALUES
  ('Text1', 'TEXT', 1),
  ('Text2', 'TEXT', 1),
  ('Text3', 'TEXT', 1),
  ('Text4', 'TEXT', 1),
  ('Text5', 'TEXT', 1),
  ('Text6', 'TEXT', 1),
  ('Text7', 'TEXT', 1),
  ('Text8', 'TEXT', 1),
  ('Text9', 'TEXT', 1),
  ('Text10', 'TEXT', 1),
  ('Text11', 'TEXT', 1),
  ('Text12', 'TEXT', 1),
  ('Text13', 'TEXT', 1),
  ('Text14', 'TEXT', 1),
  ('Text15', 'TEXT', 1),
  ('Text16', 'TEXT', 1),
  ('Text17', 'TEXT', 1),
  ('Text18', 'TEXT', 1),
  ('Text19', 'TEXT', 1),
  ('Text20', 'TEXT', 1),
  ('Text21', 'TEXT', 1),
  ('Text22', 'TEXT', 1),
  ('Text23', 'TEXT', 1),
  ('Text24', 'TEXT', 1),
  ('Text25', 'TEXT', 1),
  ('Text26', 'TEXT', 1),
  ('Text27', 'TEXT', 1),
  ('Text28', 'TEXT', 1),
  ('Text29', 'TEXT', 1),
  ('Text30', 'TEXT', 1),
  ('Number1', 'NUMBER', 1),
  ('Number2', 'NUMBER', 1),
  ('Number3', 'NUMBER', 1),
  ('Number4', 'NUMBER', 1),
  ('Number5', 'NUMBER', 1),
  ('Number6', 'NUMBER', 1),
  ('Number7', 'NUMBER', 1),
  ('Number8', 'NUMBER', 1),
  ('Number9', 'NUMBER', 1),
  ('Number10', 'NUMBER', 1),
  ('Number11', 'NUMBER', 1),
  ('Number12', 'NUMBER', 1),
  ('Number13', 'NUMBER', 1),
  ('Number14', 'NUMBER', 1),
  ('Number15', 'NUMBER', 1),
  ('Number16', 'NUMBER', 1),
  ('Number17', 'NUMBER', 1),
  ('Number18', 'NUMBER', 1),
  ('Number19', 'NUMBER', 1),
  ('Number20', 'NUMBER', 1),
  ('Cost1', 'CURRENCY', 1),
  ('Cost2', 'CURRENCY', 1),
  ('Cost3', 'CURRENCY', 1),
  ('Cost4', 'CURRENCY', 1),
  ('Cost5', 'CURRENCY', 1),
  ('Cost6', 'CURRENCY', 1),
  ('Cost7', 'CURRENCY', 1),
  ('Cost8', 'CURRENCY', 1),
  ('Cost9', 'CURRENCY', 1),
  ('Cost10', 'CURRENCY', 1),
  ('Date1', 'DATE', 1),
  ('Date2', 'DATE', 1),
  ('Date3', 'DATE', 1),
  ('Date4', 'DATE', 1),
  ('Date5', 'DATE', 1),
  ('Date6', 'DATE', 1),
  ('Date7', 'DATE', 1),
  ('Date8', 'DATE', 1),
  ('Date9', 'DATE', 1),
  ('Date10', 'DATE', 1),
  ('Start1', 'DATE', 1),
  ('Start2', 'DATE', 1),
  ('Start3', 'DATE', 1),
  ('Start4', 'DATE', 1),
  ('Start5', 'DATE', 1),
  ('Start6', 'DATE', 1),
  ('Start7', 'DATE', 1),
  ('Start8', 'DATE', 1),
  ('Start9', 'DATE', 1),
  ('Start10', 'DATE', 1),
  ('Finish1', 'DATE', 1),
  ('Finish2', 'DATE', 1),
  ('Finish3', 'DATE', 1),
  ('Finish4', 'DATE', 1),
  ('Finish5', 'DATE', 1),
  ('Finish6', 'DATE', 1),
  ('Finish7', 'DATE', 1),
  ('Finish8', 'DATE', 1),
  ('Finish9', 'DATE', 1),
  ('Finish10', 'DATE', 1),
  ('Duration1', 'DURATION', 1),
  ('Duration2', 'DURATION', 1),
  ('Duration3', 'DURATION', 1),
  ('Duration4', 'DURATION', 1),
  ('Duration5', 'DURATION', 1),
  ('Duration6', 'DURATION', 1),
  ('Duration7', 'DURATION', 1),
  ('Duration8', 'DURATION', 1),
  ('Duration9', 'DURATION', 1),
  ('Duration10', 'DURATION', 1),
  ('Flag1', 'FLAG', 1),
  ('Flag2', 'FLAG', 1),
  ('Flag3', 'FLAG', 1),
  ('Flag4', 'FLAG', 1),
  ('Flag5', 'FLAG', 1),
  ('Flag6', 'FLAG', 1),
  ('Flag7', 'FLAG', 1),
  ('Flag8', 'FLAG', 1),
  ('Flag9', 'FLAG', 1),
  ('Flag10', 'FLAG', 1),
  ('Flag11', 'FLAG', 1),
  ('Flag12', 'FLAG', 1),
  ('Flag13', 'FLAG', 1),
  ('Flag14', 'FLAG', 1),
  ('Flag15', 'FLAG', 1),
  ('Flag16', 'FLAG', 1),
  ('Flag17', 'FLAG', 1),
  ('Flag18', 'FLAG', 1),
  ('Flag19', 'FLAG', 1),
  ('Flag20', 'FLAG', 1),
  ('Outline Code1', 'OUTLINECODE', 1),
  ('Outline Code2', 'OUTLINECODE', 1),
  ('Outline Code3', 'OUTLINECODE', 1),
  ('Outline Code4', 'OUTLINECODE', 1),
  ('Outline Code5', 'OUTLINECODE', 1),
  ('Outline Code6', 'OUTLINECODE', 1),
  ('Outline Code7', 'OUTLINECODE', 1),
  ('Outline Code8', 'OUTLINECODE', 1),
  ('Outline Code9', 'OUTLINECODE', 1),
  ('Outline Code10', 'OUTLINECODE', 1),
  ('Name', 'TEXT', 0),
  ('Start', 'DATE', 0),
  ('Finish', 'DATE', 0),
  ('Duration', 'DURATION', 0),
  ('Work', 'DURATION', 0),
  ('Cost', 'CURRENCY', 0),
  ('Notes', 'TEXT', 0),
  ('WBS', 'TEXT', 0),
  ('OutlineNumber', 'TEXT', 0),
  ('OutlineLevel', 'NUMBER', 0),
  ('PercentComplete', 'NUMBER', 0),
  ('PercentWorkComplete', 'NUMBER', 0),
  ('Predecessors', 'TEXT', 0),
  ('Successors', 'TEXT', 0),
  ('ResourceNames', 'TEXT', 0),
  ('Summary', 'FLAG', 0),
  ('Milestone', 'FLAG', 0),
  ('Critical', 'FLAG', 0),
  ('Active', 'FLAG', 0),
  ('ActualStart', 'DATE', 0),
  ('ActualFinish', 'DATE', 0),
  ('ActualDuration', 'DURATION', 0),
  ('ActualWork', 'DURATION', 0),
  ('ActualCost', 'CURRENCY', 0),
  ('RemainingDuration', 'DURATION', 0),
  ('RemainingWork', 'DURATION', 0),
  ('RemainingCost', 'CURRENCY', 0),
  ('BaselineStart', 'DATE', 0),
  ('BaselineFinish', 'DATE', 0),
  ('BaselineDuration', 'DURATION', 0),
  ('BaselineWork', 'DURATION', 0),
  ('BaselineCost', 'CURRENCY', 0),
  ('Baseline1Cost', 'CURRENCY', 0),
  ('Deadline', 'DATE', 0),
  ('ConstraintType', 'TEXT', 0),
  ('ConstraintDate', 'DATE', 0),
  ('Priority', 'NUMBER', 0),
  ('TotalSlack', 'DURATION', 0),
  ('FreeSlack', 'DURATION', 0),
  ('EarlyStart', 'DATE', 0),
  ('EarlyFinish', 'DATE', 0),
  ('LateStart', 'DATE', 0),
  ('LateFinish', 'DATE', 0),
  ('FixedCost', 'CURRENCY', 0),
  ('CostVariance', 'CURRENCY', 0),
  ('StartVariance', 'DURATION', 0),
  ('FinishVariance', 'DURATION', 0);

CREATE OR REPLACE VIEW `vw_project_visible_field` AS
SELECT pf.`file_guid`,
       pf.`field_name`,
       COALESCE(pf.`display_name`, pf.`field_name`) AS `display_name`,
       COALESCE(pf.`data_type`, fc.`data_type`)     AS `data_type`,
       pf.`non_empty_count`,
       pf.`force_visible`
FROM `project_field` pf
JOIN `field_catalog` fc ON fc.`field_name` = pf.`field_name`
WHERE pf.`non_empty_count` > 0 OR pf.`force_visible` = 1;

CREATE OR REPLACE VIEW `vw_task_live` AS
SELECT *
FROM `task_current`
WHERE `is_deleted` = 0;

CREATE OR REPLACE VIEW `vw_task_change_count` AS
SELECT `file_guid`,
       `task_uid`,
       COUNT(*)          AS `change_count`,
       MAX(`changed_at`) AS `last_changed_at`
FROM `task_field_change`
GROUP BY `file_guid`, `task_uid`;
