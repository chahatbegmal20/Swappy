import type { Metadata } from "next";
import { LegalPage } from "@/components/legal-page";

export const metadata: Metadata = {
  title: "Privacy Policy",
  description: "Privacy Policy for Swappy Studio.",
};

export default function PrivacyPage() {
  return (
    <LegalPage title="Privacy Policy" updated="24 December 2026">
      <section>
        <h2>1. Who this covers</h2>
        <p>
          This policy explains how Swappy Studio handles personal information when you
          use{" "}
          <a href="https://www.swappystudio.com" className="text-champagne hover:text-champagne-bright">
            www.swappystudio.com
          </a>
          .
        </p>
      </section>

      <section>
        <h2>2. Information we collect</h2>
        <ul>
          <li>Account details you provide, such as name, email, and phone number.</li>
          <li>
            Sign-in details from Google or TikTok. TikTok login can share your TikTok
            user id, display name, and profile picture.
          </li>
          <li>Profile details you save in Settings.</li>
          <li>Projects, uploads, scores, downloads, and agent chat messages.</li>
          <li>Session activity used to keep you signed in and to end idle sessions.</li>
        </ul>
      </section>

      <section>
        <h2>3. How we use it</h2>
        <ul>
          <li>To create and secure your account.</li>
          <li>To score content, show trends, and run the studio features you use.</li>
          <li>To remember your projects, uploads, and agent chat.</li>
          <li>To apply plan limits, including 2 free prompts refreshed every 28 days.</li>
        </ul>
      </section>

      <section>
        <h2>4. TikTok login</h2>
        <p>
          If you choose Continue with TikTok, TikTok asks you to approve basic profile
          access. Swappy Studio uses that approval only to sign you in and show your
          TikTok display name and picture. We do not post to TikTok from this login.
        </p>
      </section>

      <section>
        <h2>5. Service providers</h2>
        <p>
          We use hosting, database, storage, and AI providers to run the site. Those
          providers process data only to deliver the service. AI features may send the
          prompt, and a draft or file you attach, to the model provider so it can
          return a score or reply. Users do not paste AI keys into Swappy Studio.
        </p>
      </section>

      <section>
        <h2>6. Sharing</h2>
        <p>
          We do not sell your personal information. We share it only with providers
          that run the service, or when the law requires it.
        </p>
      </section>

      <section>
        <h2>7. Retention and security</h2>
        <p>
          We keep account and project data while your account is active, and for as
          long as needed to run the service or meet legal duties. Sign-in sessions end
          after 1 hour of inactivity. We use access controls and encrypted connections
          where the hosting setup provides them.
        </p>
      </section>

      <section>
        <h2>8. Your choices</h2>
        <p>
          You can review and update profile details in Settings. You can stop using
          TikTok or Google sign-in by using another sign-in method on your account.
          To ask for a copy or removal of your account data, sign in and send the
          request from your account.
        </p>
      </section>

      <section>
        <h2>9. Changes</h2>
        <p>
          We may update this policy when the product changes. The date at the top of
          this page shows the latest version.
        </p>
      </section>
    </LegalPage>
  );
}
