
from app.gmail_sender import send_email


print("GMAIL SENDING TEST")
print("------------------")

recipient = input("Recipient Gmail address: ").strip()

subject = "Acquisition OS - Gmail integration test"

body = """Hey!

This is a test email sent through the Gmail API.

Your Acquisition OS Gmail integration is working!

Regards,
Acquisition OS
"""

print("\nRecipient:", recipient)
print("Subject:", subject)

confirm = input("\nSend this test email? (yes/no): ").strip().lower()

if confirm == "yes":
    try:
        result = send_email(
            recipient,
            subject,
            body,
        )

        print("\nEMAIL SENT SUCCESSFULLY!")
        print("Message ID:", result["message_id"])
        print("Recipient:", result["recipient"])

    except Exception as error:
        print("\nEMAIL SENDING FAILED:")
        print(error)

else:
    print("\nTest cancelled.")
