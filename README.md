# TripSplit – Arunachal Trip Expense Splitter

A beginner-friendly full-stack expense splitter built with **Python, Flask, SQLite, HTML, CSS and a small amount of JavaScript**.

## Features
- Create trips and add any number of friends.
- Record an expense, choose who paid, and choose which friends share it.
- Equal and subset splits with exact paise handling.
- Balance dashboard showing total expenditure, amount paid, actual share and remaining net balance.
- Expense history and repayment history.
- Minimum-transfer settlement using a backtracking search for the smallest number of transfers.
- Record full or partial repayments; balances and suggested transfers update after each payment.
- Responsive layout for laptop and mobile.

## Requirements
- Python 3.10 or newer
- VS Code (recommended)

## Run locally (Windows)
1. Extract the ZIP and open the `arunachal_trip_expense_splitter` folder in VS Code.
2. Open the VS Code terminal in that folder.
3. Create a virtual environment:

   ```powershell
   py -m venv venv
   ```
4. Activate it:

   ```powershell
   .\venv\Scripts\Activate.ps1
   ```
   If PowerShell blocks activation, use Command Prompt and run `venv\Scripts\activate.bat`.
5. Install Flask:

   ```powershell
   py -m pip install -r requirements.txt
   ```
6. Start the app:

   ```powershell
   py app.py
   ```
7. Open `http://127.0.0.1:5000` in your browser.

The SQLite database file `trip_splitter.db` is created automatically when the app starts.

## Example to test
Create a trip named `Arunachal Trip` with:
`Aarav, Bhavya, Charan, Diya`

Add these expenses:
1. `Tawang Roadside Momos`, ₹400, paid by Aarav, select all four friends.
2. `Shared Sumo Cab`, ₹900, paid by Bhavya, select Bhavya, Charan and Diya.

You can then add more expenses to see the balances and settlement plan update.

**Note about the recruitment PDF's restaurant example:** its ₹1,110 restaurant bill is itemized (Thukpa with 5% GST, a platter with 18% GST and water with 0% GST). This version does not include item-level ordering or proportional GST yet. The selected bonus features are exact paise math, minimum transfers and partial payment tracking.

## API endpoints
- `POST /api/trips` – create a trip. JSON example:
  ```json
  {"name":"Weekend trip","participants":["Aarav","Bhavya","Charan"]}
  ```
- `GET /api/trips` – list trips.
- `GET /api/trips/<trip_id>` – get trip dashboard, expenses, payment history and suggested settlements.
- `POST /api/trips/<trip_id>/expenses` – add an expense. JSON example:
  ```json
  {"title":"Cab","amount":"900.00","paid_by":2,"participants":[2,3],"split_type":"subset"}
  ```
- `POST /api/trips/<trip_id>/payments` – record a repayment. JSON example:
  ```json
  {"payer_id":3,"receiver_id":1,"amount":"25.00"}
  ```

## How the calculations work

### 1. Exact paise splitting
The amount is converted to integer paise before it is split. For example, ₹100 is stored as 10,000 paise. `divmod(10000, 3)` gives a base share of 3,333 paise and a remainder of 1. The first person receives one extra paise, so the shares are ₹33.34, ₹33.33 and ₹33.33. Their sum is exactly ₹100.

### 2. Net balance
For each friend:

`net balance = total paid - actual share - repayments sent + repayments received`

- Positive balance: the friend should receive money.
- Negative balance: the friend still owes money.
- Zero: settled.

### 3. Minimum transfers
The app uses a backtracking search. It takes the first person with a non-zero balance and tries settling them with each person who has the opposite sign. It recursively checks the remaining balances and chooses the option that results in the fewest transfers. This is an exact search for the minimum transfer count, but it can become slow as the group gets large; it is intended for ordinary small trip groups.

### 4. Partial repayments
When a repayment is recorded, the app stores the payer, receiver and amount in the `payments` table. On the next dashboard calculation, that amount is applied to both people's balances. The app checks that the payment does not exceed the amount currently owed to that receiver.

## Before deployment
- Replace the development `secret_key` in `app.py` with a secure environment variable.
- Turn off Flask debug mode.
- Use a persistent database service or persistent disk for deployment. A local SQLite file on an ephemeral host may be lost on redeployment.
- Test the app with custom cases before submitting.

## Project structure
```
arunachal_trip_expense_splitter/
├── app.py
├── requirements.txt
├── README.md
├── templates/
│   ├── index.html
│   └── trip.html
└── static/
    ├── app.js
    └── style.css
```
