import type { Metadata } from "next";
import { LegalPage } from "@/components/legal-page";

export const metadata: Metadata = {
  title: "Terms of Service",
  description: "Terms of Service for Swappy Studio.",
};

export default function TermsPage() {
  return (
    <LegalPage title="Terms of Service" updated="24 December 2026">
      <section>
        <h2>1. The service</h2>
        <p>
          Swappy Studio is a website at{" "}
          <a href="https://www.swappystudio.com" className="text-champagne hover:text-champagne-bright">
            www.swappystudio.com
          </a>
          . It is an AI app for content creators. Create, update, predict, and
          scale your content using AI and recommendations. These terms apply when you use the site.
        </p>
      </section>

      <section>
        <h2>2. Accounts</h2>
        <p>
          You can create an account with email and password, a phone number, Google,
          or TikTok. You are responsible for the activity on your account. Keep your
          sign-in details private. Sessions end after 1 hour of inactivity.
        </p>
      </section>

      <section>
        <h2>3. Your content</h2>
        <p>
          You keep ownership of the drafts, files, and text you upload or write in
          Swappy Studio. You give us permission to store and process that content so
          the service can score it, show it back to you, and provide the features you
          ask for. Upload only content you have the right to use.
        </p>
      </section>

      <section>
        <h2>4. Scores, trends, and agent replies</h2>
        <p>
          Scores, trend notes, and agent replies are guidance for creators. They are
          not a promise of views, sales, or platform results. Check important decisions
          yourself before you publish.
        </p>
      </section>

      <section>
        <h2>5. Plans</h2>
        <p>
          Plans are shown on the Plans page in Australian dollars. Silver is A$9,
          Platinum is A$15 and Radiant is A$29 a week. Business is A$59 and Business
          Plus is A$99 a week. Stripe takes the payment. Platinum includes 20 videos
          a week and Radiant includes 40, counting updates. Free accounts include 2
          free prompts at signup, refreshed every 28 days.
        </p>
      </section>

      <section>
        <h2>6. Acceptable use</h2>
        <ul>
          <li>Do not use the site to break the law or harm other people.</li>
          <li>Do not try to access another person’s account or data.</li>
          <li>Do not upload malware or attempt to disrupt the service.</li>
          <li>Do not misuse TikTok, Google, or other sign-in providers.</li>
        </ul>
      </section>

      <section>
        <h2>7. Availability</h2>
        <p>
          We may change, pause, or stop features as the product develops. We aim to
          keep the site available, but we do not guarantee uninterrupted access.
        </p>
      </section>

      <section>
        <h2>8. Ending use</h2>
        <p>
          You may stop using Swappy Studio at any time. We may suspend an account that
          breaks these terms or puts the service or other users at risk.
        </p>
      </section>

      <section>
        <h2>9. Contact</h2>
        <p>
          Questions about these terms can be raised from your signed-in account on
          Swappy Studio. The Privacy Policy explains how account data is handled.
        </p>
      </section>
    </LegalPage>
  );
}
