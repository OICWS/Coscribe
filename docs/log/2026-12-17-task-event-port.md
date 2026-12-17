# Receive task events when the default port is busy (shipped)

The listener could stay offline while another program held port 8790.
Its error referred to a setting the user could no longer find.

## Shipped

The listener asks the OS for a free loopback port on a default conflict.
The task reports the bound address. A configured port stays fixed, including
an explicitly configured 8790. See decision 0083.

## Not verified

The local test ran on Linux. Windows exclusive socket conflicts need Windows CI.
