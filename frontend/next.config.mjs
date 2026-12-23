/** @type {import('next').NextConfig} */
const config = { output: process.env.DOCKER_BUILD ? "standalone" : undefined, poweredByHeader: false, turbopack: { root: import.meta.dirname } };
export default config;
