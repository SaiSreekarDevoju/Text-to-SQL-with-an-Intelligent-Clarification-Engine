const backend='http://127.0.0.1:'+(process.env.API_PORT||'8000');
export default {output:'standalone',experimental:{cpus:2},async rewrites(){return {beforeFiles:[{source:'/api/:path*',destination:backend+'/api/:path*'}]};}};
