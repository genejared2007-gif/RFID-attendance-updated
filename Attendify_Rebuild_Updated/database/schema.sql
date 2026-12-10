CREATE DATABASE IF NOT EXISTS rfid_attendance_python CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE rfid_attendance_python;

CREATE TABLE IF NOT EXISTS users (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 username VARCHAR(80) NOT NULL UNIQUE,
 full_name VARCHAR(160) NOT NULL,
 password_hash VARCHAR(255) NOT NULL,
 role ENUM('admin','professor','student') NOT NULL,
 student_id BIGINT UNSIGNED NULL,
 is_active TINYINT(1) NOT NULL DEFAULT 1,
 created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
 UNIQUE KEY uq_users_student_id (student_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS departments (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 code VARCHAR(30) NOT NULL,
 name VARCHAR(160) NOT NULL,
 created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
 UNIQUE KEY uq_department_code (code),
 UNIQUE KEY uq_department_name (name)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS courses (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 department_id BIGINT UNSIGNED NOT NULL,
 code VARCHAR(30) NOT NULL,
 name VARCHAR(160) NOT NULL,
 created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
 UNIQUE KEY uq_course_code (code),
 CONSTRAINT fk_course_department FOREIGN KEY (department_id) REFERENCES departments(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS sections (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 course_id BIGINT UNSIGNED NOT NULL,
 name VARCHAR(60) NOT NULL,
 created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
 UNIQUE KEY uq_section_name (course_id,name),
 CONSTRAINT fk_section_course FOREIGN KEY (course_id) REFERENCES courses(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS students (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 student_no VARCHAR(50) NOT NULL UNIQUE,
 full_name VARCHAR(160) NOT NULL,
 year_level VARCHAR(40) NULL,
 course_section VARCHAR(100) NOT NULL DEFAULT '',
 course_id BIGINT UNSIGNED NULL,
 section_id BIGINT UNSIGNED NULL,
 rfid_uid VARCHAR(64) NULL UNIQUE,
 is_active TINYINT(1) NOT NULL DEFAULT 1,
 created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
 updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
 CONSTRAINT fk_student_course FOREIGN KEY (course_id) REFERENCES courses(id),
 CONSTRAINT fk_student_section FOREIGN KEY (section_id) REFERENCES sections(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS class_catalog (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 code VARCHAR(50) NOT NULL,
 name VARCHAR(160) NOT NULL,
 subject VARCHAR(160) NOT NULL DEFAULT '',
 created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
 UNIQUE KEY uq_catalog_code (code)
) ENGINE=InnoDB;

-- One row per professor assignment: class + section + professor + days/time.
CREATE TABLE IF NOT EXISTS classes (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 catalog_id BIGINT UNSIGNED NULL,
 class_code VARCHAR(120) NOT NULL UNIQUE,
 class_name VARCHAR(160) NOT NULL,
 subject VARCHAR(160) NOT NULL DEFAULT '',
 section VARCHAR(100) NOT NULL DEFAULT '',
 section_id BIGINT UNSIGNED NULL,
 schedule_days VARCHAR(40) NOT NULL DEFAULT '',
 professor_id BIGINT UNSIGNED NOT NULL,
 school_start TIME NOT NULL DEFAULT '08:00:00',
 school_end TIME NULL,
 late_grace_minutes INT NOT NULL DEFAULT 0,
 absent_cutoff TIME NOT NULL DEFAULT '09:00:00',
 is_active TINYINT(1) NOT NULL DEFAULT 1,
 created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
 CONSTRAINT fk_class_professor FOREIGN KEY (professor_id) REFERENCES users(id),
 CONSTRAINT fk_class_catalog FOREIGN KEY (catalog_id) REFERENCES class_catalog(id),
 CONSTRAINT fk_class_section FOREIGN KEY (section_id) REFERENCES sections(id),
 CONSTRAINT uq_class_section UNIQUE (catalog_id, section_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS class_enrollments (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 class_id BIGINT UNSIGNED NOT NULL,
 student_id BIGINT UNSIGNED NOT NULL,
 is_active TINYINT(1) NOT NULL DEFAULT 1,
 enrolled_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
 UNIQUE KEY uq_class_student (class_id, student_id),
 FOREIGN KEY (class_id) REFERENCES classes(id),
 FOREIGN KEY (student_id) REFERENCES students(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS devices (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 device_name VARCHAR(100) NOT NULL,
 api_key_hash CHAR(64) NOT NULL UNIQUE,
 active_class_id BIGINT UNSIGNED NULL,
 last_seen_at DATETIME NULL,
 last_ip VARCHAR(45) NULL,
 wifi_rssi INT NULL,
 queued_scans INT NULL,
 firmware VARCHAR(40) NULL,
 is_active TINYINT(1) NOT NULL DEFAULT 1,
 updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
 FOREIGN KEY (active_class_id) REFERENCES classes(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS attendance (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 student_id BIGINT UNSIGNED NOT NULL,
 class_id BIGINT UNSIGNED NOT NULL,
 attendance_date DATE NOT NULL,
 time_in DATETIME NULL,
 time_out DATETIME NULL,
 status ENUM('on_time','late','absent','excused') NOT NULL DEFAULT 'absent',
 source VARCHAR(20) NOT NULL DEFAULT 'system',
 note TEXT NULL,
 event_id VARCHAR(100) NULL UNIQUE,
 created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
 updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
 UNIQUE KEY uq_attendance_student_class_day (student_id,class_id,attendance_date),
 FOREIGN KEY (student_id) REFERENCES students(id),
 FOREIGN KEY (class_id) REFERENCES classes(id)
) ENGINE=InnoDB;
