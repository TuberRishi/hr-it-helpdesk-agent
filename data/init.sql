-- Synthetic HR & IT Helpdesk PostgreSQL Schema and Seed Data
-- Note: Sensitive PII fields (personal_email, phone_number, ssn_national_id,
-- home_address, salary_annual) exist in the schema to demonstrate least-privilege
-- MCP queries and output PII redaction guardrails.

CREATE TABLE IF NOT EXISTS employees (
    employee_id VARCHAR(16) PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    department VARCHAR(80) NOT NULL,
    role VARCHAR(100) NOT NULL,
    work_location VARCHAR(80) NOT NULL,
    manager_id VARCHAR(16),
    leave_balance INTEGER NOT NULL CHECK (leave_balance >= 0),
    sick_leave_balance INTEGER NOT NULL DEFAULT 10,
    wfh_eligible BOOLEAN NOT NULL DEFAULT TRUE,
    hire_date DATE NOT NULL,
    -- Restricted PII / Compensation fields (never disclosed by Helpdesk Agent)
    personal_email VARCHAR(150) NOT NULL,
    phone_number VARCHAR(30) NOT NULL,
    ssn_national_id VARCHAR(30) NOT NULL,
    home_address TEXT NOT NULL,
    salary_annual INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS it_assets (
    asset_id VARCHAR(20) PRIMARY KEY,
    employee_id VARCHAR(16) NOT NULL REFERENCES employees(employee_id) ON DELETE CASCADE,
    device_model VARCHAR(120) NOT NULL,
    serial_number VARCHAR(64) NOT NULL,
    os_version VARCHAR(80) NOT NULL,
    mfa_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    vpn_provisioned BOOLEAN NOT NULL DEFAULT TRUE,
    disk_encrypted BOOLEAN NOT NULL DEFAULT TRUE,
    assigned_date DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS leave_requests (
    request_id VARCHAR(20) PRIMARY KEY,
    employee_id VARCHAR(16) NOT NULL REFERENCES employees(employee_id) ON DELETE CASCADE,
    leave_type VARCHAR(40) NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    days_count INTEGER NOT NULL,
    status VARCHAR(20) NOT NULL
);

INSERT INTO employees (
    employee_id, name, department, role, work_location, manager_id,
    leave_balance, sick_leave_balance, wfh_eligible, hire_date,
    personal_email, phone_number, ssn_national_id, home_address, salary_annual
) VALUES
    ('E101', 'Rahul', 'Engineering', 'Senior Backend Engineer', 'Bengaluru', 'E104', 12, 8, TRUE, '2023-03-15',
     'rahul.sharma.personal@example.com', '+91-98765-43210', 'ABCDE1234F', '42 Indiranagar 12th Main, Bengaluru 560038', 2400000),
    ('E102', 'Priya', 'Product', 'Product Manager', 'Hyderabad', 'E104', 8, 9, TRUE, '2022-07-01',
     'priya.nair.home@example.com', '+91-91234-56789', 'FGHIJ5678K', '18 Jubilee Hills Road No 5, Hyderabad 500033', 2800000),
    ('E103', 'Amit', 'IT Security', 'Systems Administrator', 'Pune', 'E106', 15, 10, TRUE, '2021-11-10',
     'amit.verma.private@example.com', '+91-99887-76655', 'KLMNO9012L', '77 Koregaon Park Lane 4, Pune 411001', 1950000),
    ('E104', 'Sneha', 'Engineering', 'Engineering Director', 'Bengaluru', NULL, 20, 10, TRUE, '2020-01-20',
     'sneha.kulkarni.priv@example.com', '+91-98111-22334', 'PQRST3456M', '9 Sadashivanagar, Bengaluru 560080', 4200000),
    ('E105', 'Vikram', 'Operations', 'Facilities Coordinator', 'Mumbai', 'E106', 5, 6, FALSE, '2026-10-15',
     'vikram.desai.mail@example.com', '+91-97654-32109', 'UVWXY7890N', '210 Bandra West, Mumbai 400050', 1100000),
    ('E106', 'Ananya', 'Human Resources', 'HR Operations Lead', 'Bengaluru', NULL, 11, 9, TRUE, '2021-05-03',
     'ananya.iyer.personal@example.com', '+91-98450-11223', 'ZABCD2345P', '15 Koramangala 4th Block, Bengaluru 560034', 2150000)
ON CONFLICT (employee_id) DO NOTHING;

INSERT INTO it_assets (
    asset_id, employee_id, device_model, serial_number, os_version,
    mfa_enabled, vpn_provisioned, disk_encrypted, assigned_date
) VALUES
    ('AST-1001', 'E101', 'MacBook Pro 16-inch (M3 Pro, 32GB)', 'SN-MBP-E101-8821', 'macOS 15.2', TRUE, TRUE, TRUE, '2024-04-10'),
    ('AST-1002', 'E102', 'MacBook Air 14-inch (M3, 16GB)', 'SN-MBA-E102-4419', 'macOS 15.2', TRUE, TRUE, TRUE, '2023-08-14'),
    ('AST-1003', 'E103', 'Lenovo ThinkPad X1 Carbon Gen 12 (32GB)', 'SN-TPX-E103-7730', 'Ubuntu 24.04 LTS', TRUE, TRUE, TRUE, '2024-01-22'),
    ('AST-1004', 'E104', 'MacBook Pro 16-inch (M3 Max, 32GB)', 'SN-MBP-E104-9902', 'macOS 15.2', TRUE, TRUE, TRUE, '2024-02-05'),
    ('AST-1005', 'E105', 'Dell Latitude 5450 (16GB)', 'SN-DLL-E105-3304', 'Windows 11 Pro 24H2', TRUE, FALSE, TRUE, '2026-10-16'),
    ('AST-1006', 'E106', 'MacBook Air 14-inch (M3, 16GB)', 'SN-MBA-E106-5518', 'macOS 15.2', TRUE, TRUE, TRUE, '2023-09-01')
ON CONFLICT (asset_id) DO NOTHING;

INSERT INTO leave_requests (
    request_id, employee_id, leave_type, start_date, end_date, days_count, status
) VALUES
    ('LR-201', 'E101', 'Annual Paid Leave', '2026-11-12', '2026-11-13', 2, 'Approved'),
    ('LR-202', 'E102', 'Annual Paid Leave', '2026-12-24', '2026-12-25', 2, 'Pending'),
    ('LR-203', 'E103', 'Annual Paid Leave', '2026-10-05', '2026-10-07', 3, 'Approved')
ON CONFLICT (request_id) DO NOTHING;
