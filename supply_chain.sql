CREATE DATABASE supply_chain_db;
USE supply_chain_db;
CREATE TABLE users (
    user_id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM(
        'Administrator',
        'Procurement Manager',
        'Logistics Manager',
        'Management'
    ) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    is_active BOOLEAN DEFAULT TRUE
);
SHOW TABLES;


USE supply_chain_db;

CREATE TABLE suppliers (
    supplier_id INT AUTO_INCREMENT PRIMARY KEY,
    supplier_name VARCHAR(150) NOT NULL,
    contact_person VARCHAR(100),
    email VARCHAR(100),
    phone VARCHAR(20),
    address TEXT,
    city VARCHAR(100),
    country VARCHAR(100),
    product_category VARCHAR(100),
    reliability_rating DECIMAL(3,2),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
SHOW TABLES;
USE supply_chain_db;

CREATE TABLE procurement (
    procurement_id INT AUTO_INCREMENT PRIMARY KEY,
    purchase_order_number VARCHAR(50) NOT NULL UNIQUE,
    supplier_id INT NOT NULL,
    order_date DATE NOT NULL,
    expected_delivery_date DATE,
    total_amount DECIMAL(12,2),
    order_status ENUM(
        'Pending',
        'Approved',
        'Ordered',
        'Received',
        'Cancelled'
    ) DEFAULT 'Pending',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (supplier_id)
        REFERENCES suppliers(supplier_id)
);
SHOW TABLES;
USE supply_chain_db;

CREATE TABLE inventory (
    product_id INT AUTO_INCREMENT PRIMARY KEY,
    product_name VARCHAR(150) NOT NULL,
    product_category VARCHAR(100),
    sku VARCHAR(50) UNIQUE,
    quantity_available INT DEFAULT 0,
    reorder_level INT DEFAULT 10,
    unit_price DECIMAL(10,2),
    warehouse_location VARCHAR(150),
    supplier_id INT,
    last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    FOREIGN KEY (supplier_id)
        REFERENCES suppliers(supplier_id)
);
SHOW TABLES;
USE supply_chain_db;

CREATE TABLE shipments (
    shipment_id INT AUTO_INCREMENT PRIMARY KEY,
    tracking_number VARCHAR(50) NOT NULL UNIQUE,
    procurement_id INT,
    origin VARCHAR(150),
    destination VARCHAR(150),
    shipping_mode VARCHAR(50),
    shipment_date DATE,
    expected_delivery_date DATE,
    actual_delivery_date DATE,
    shipment_status ENUM(
        'Pending',
        'In Transit',
        'Delivered',
        'Delayed',
        'Cancelled'
    ) DEFAULT 'Pending',
    actual_shipping_days INT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (procurement_id)
        REFERENCES procurement(procurement_id)
);
SHOW TABLES;

USE supply_chain_db;

CREATE TABLE prediction_history (
    prediction_id INT NOT NULL AUTO_INCREMENT,
    username VARCHAR(100) DEFAULT NULL,
    shipping_mode VARCHAR(50) DEFAULT NULL,
    market VARCHAR(50) DEFAULT NULL,
    order_region VARCHAR(100) DEFAULT NULL,
    category_name VARCHAR(100) DEFAULT NULL,
    scheduled_days INT DEFAULT NULL,
    predicted_days DECIMAL(6,2) DEFAULT NULL,
    created_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (prediction_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE dataco_historical_records (
    record_id INT NOT NULL AUTO_INCREMENT,
    order_id BIGINT DEFAULT NULL,
    shipping_mode VARCHAR(100) DEFAULT NULL,
    scheduled_days INT DEFAULT NULL,
    market VARCHAR(100) DEFAULT NULL,
    order_region VARCHAR(150) DEFAULT NULL,
    category_name VARCHAR(150) DEFAULT NULL,
    customer_segment VARCHAR(100) DEFAULT NULL,
    order_item_quantity INT DEFAULT NULL,
    product_price DECIMAL(12,2) DEFAULT NULL,
    order_month INT DEFAULT NULL,
    order_day INT DEFAULT NULL,
    actual_shipping_days INT DEFAULT NULL,
    PRIMARY KEY (record_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;