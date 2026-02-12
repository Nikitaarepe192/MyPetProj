import AdminJS from "adminjs";

// Placeholder entrypoint for AdminJS integration.
// Attach AdminJS to your preferred Node server (Express/Fastify) if needed.
// Current admin UI is React + Ant Design in src/.

const admin = new AdminJS({
  rootPath: "/admin",
  branding: {
    companyName: "Sushi Admin"
  }
});

export default admin;
