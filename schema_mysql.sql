-- Optional: the app creates all of this automatically. Provided for reference / manual setup.
CREATE DATABASE IF NOT EXISTS granthlok CHARACTER SET utf8mb4;
USE granthlok;
CREATE TABLE IF NOT EXISTS users(id INT AUTO_INCREMENT PRIMARY KEY, username VARCHAR(254) UNIQUE, email VARCHAR(254) UNIQUE, password_hash VARCHAR(255), role VARCHAR(20) NOT NULL DEFAULT 'librarian', is_active TINYINT(1) NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS books(id INT AUTO_INCREMENT PRIMARY KEY, accession_no VARCHAR(50) UNIQUE NOT NULL, title VARCHAR(255) NOT NULL,
  author VARCHAR(150), isbn VARCHAR(30), category VARCHAR(80), publisher VARCHAR(150), year VARCHAR(10), copies INT DEFAULT 1, available INT DEFAULT 1);
CREATE TABLE IF NOT EXISTS members(id INT AUTO_INCREMENT PRIMARY KEY, member_code VARCHAR(50) UNIQUE NOT NULL, name VARCHAR(150) NOT NULL,
  member_type VARCHAR(30), phone VARCHAR(20), address VARCHAR(255), joined VARCHAR(10));
CREATE TABLE IF NOT EXISTS transactions(id INT AUTO_INCREMENT PRIMARY KEY, book_id INT, member_id INT, issue_date VARCHAR(10), due_date VARCHAR(10),
  return_date VARCHAR(10), fine INT DEFAULT 0, FOREIGN KEY(book_id) REFERENCES books(id), FOREIGN KEY(member_id) REFERENCES members(id));
