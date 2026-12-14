# OrderFlow - Order & Inventory Management

OrderFlow is a small deterministic Python service used to demonstrate version-aware
code retrieval and repair in CodeIR. Orders reserve inventory, payments are captured
through an in-process gateway, and shipping dispatches reserved stock.

## Run the tests

    python -m pytest -q

No network, database server or payment provider is required.
